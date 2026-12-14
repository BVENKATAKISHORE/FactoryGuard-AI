"""Transparent operational and financial exposure calculations."""

from typing import Any

import pandas as pd


def _column(frame: pd.DataFrame, name: str, default: float = 0.0) -> pd.Series:
    if name not in frame.columns:
        return pd.Series(default, index=frame.index, dtype=float)
    return pd.to_numeric(frame[name], errors="coerce").fillna(default)


def estimate_order_impact(
    orders: pd.DataFrame,
    line_id: str,
    risk_score: int,
    delay_multiplier: float = 1.0,
) -> list[dict[str, Any]]:
    """Compatibility estimate for each order; see estimate_business_impact for full analysis."""
    required = {
        "order_id",
        "line_id",
        "quantity",
        "due_at",
        "unit_margin_usd",
        "late_penalty_usd",
    }
    missing = required.difference(orders.columns)
    if missing:
        raise ValueError(f"Orders data is missing columns: {', '.join(sorted(missing))}")
    if not 0 <= risk_score <= 100:
        raise ValueError("risk_score must be between 0 and 100.")
    if not 0.0 <= delay_multiplier <= 5.0:
        raise ValueError("delay_multiplier must be between 0 and 5.")

    estimated_delay = max(0.0, min(24.0, risk_score / 100.0 * 12.0 * delay_multiplier))
    current_time = pd.Timestamp.now(tz="UTC")
    results = []
    line_orders = orders.loc[orders["line_id"].astype(str) == str(line_id)].copy()
    line_orders["due_sort"] = pd.to_datetime(
        line_orders["due_at"], utc=True, errors="coerce"
    )
    line_orders = line_orders.sort_values("due_sort")
    remaining_exposed_units = max(0.0, estimated_delay / 24.0) * float(
        _column(line_orders, "quantity").sum()
    )
    for row in line_orders.itertuples(index=False):
        quantity = max(0.0, float(row.quantity))
        exposed_units = min(quantity, remaining_exposed_units)
        remaining_exposed_units -= exposed_units
        due_at = pd.to_datetime(row.due_at, utc=True, errors="coerce")
        hours_to_due = (
            max(0.0, (due_at - current_time).total_seconds() / 3600.0)
            if not pd.isna(due_at)
            else 0.0
        )
        lateness_cost = (
            float(row.late_penalty_usd)
            if exposed_units > 0 and hours_to_due <= estimated_delay
            else 0.0
        )
        results.append(
            {
                "order_id": str(row.order_id),
                "machine_id": "",
                "line_id": str(row.line_id),
                "expected_delay_hours": round(estimated_delay, 1),
                "exposed_units": round(exposed_units, 1),
                "estimated_financial_impact": round(
                    exposed_units * float(row.unit_margin_usd) + lateness_cost, 2
                ),
                "currency": "USD",
                "estimate_basis": (
                    "synthetic scenario estimate; order exposure assigned by due date "
                    "using lost output and generated order margin/late-penalty inputs"
                ),
            }
        )
    return results


def estimate_line_impact(
    orders: pd.DataFrame,
    line_id: str,
    machine_id: str,
    risk_score: int,
    delay_multiplier: float = 1.0,
) -> list[dict[str, Any]]:
    estimates = estimate_order_impact(orders, line_id, risk_score, delay_multiplier)
    for estimate in estimates:
        estimate["machine_id"] = machine_id
    return estimates


def estimate_business_impact(
    machine: dict[str, Any],
    production: pd.DataFrame,
    orders: pd.DataFrame,
    inventory: dict[str, Any],
    risk_score: int,
    disruption_probability: float,
    estimated_downtime_hours: float | None = None,
) -> dict[str, Any]:
    """Calculate potential, expected, and order-level exposure from dataset values.

    Financial estimates use only generated order economics. All output and
    recovery assumptions are disclosed; no realized loss is implied.
    """
    if not 0 <= int(risk_score) <= 100:
        raise ValueError("risk_score must be between 0 and 100.")
    if not 0.0 <= disruption_probability <= 1.0:
        raise ValueError("disruption_probability must be between 0 and 1.")
    if estimated_downtime_hours is None:
        estimated_downtime_hours = max(0.25, min(8.0, risk_score / 100.0 * 8.0))
    if not 0.0 <= estimated_downtime_hours <= 72.0:
        raise ValueError("estimated_downtime_hours must be between 0 and 72.")

    machine_id = str(machine["machine_id"])
    line_id = str(machine["line_id"])
    machine_history = production.loc[
        production["machine_id"].astype(str) == machine_id
    ].sort_values("timestamp")
    if machine_history.empty:
        raise ValueError(f"No production history is available for machine {machine_id}.")
    latest = machine_history.iloc[-1]
    target_per_hour = max(0.0, float(latest["target_output"]) / 4.0)
    actual_per_hour = max(0.0, float(latest["actual_output"]) / 4.0)
    lost_units = target_per_hour * estimated_downtime_hours

    line_orders = orders.loc[orders["line_id"].astype(str) == line_id].copy()
    unit_margin = _column(line_orders, "unit_margin_usd")
    weighted_margin = (
        float((_column(line_orders, "quantity") * unit_margin).sum())
        / float(_column(line_orders, "quantity").sum())
        if float(_column(line_orders, "quantity").sum()) > 0
        else None
    )
    potential_value = lost_units * weighted_margin if weighted_margin is not None else None

    compatible = production.loc[
        (production["line_id"].astype(str) == line_id)
        & (production["machine_id"].astype(str) != machine_id)
    ]
    latest_compatible = (
        compatible.sort_values("timestamp")
        .groupby("machine_id", as_index=False, group_keys=False)
        .tail(1)
    )
    alternative_capacity = float(
        (
            _column(latest_compatible, "target_output")
            - _column(latest_compatible, "actual_output")
        ).clip(lower=0).sum()
        / 4.0
    )
    projected_recovery_hours = (
        estimated_downtime_hours
        if alternative_capacity >= target_per_hour
        else estimated_downtime_hours
        + max(0.0, target_per_hour - alternative_capacity)
        / max(target_per_hour, 1.0)
        * estimated_downtime_hours
    )

    available_material = max(
        0.0,
        float(inventory.get("quantity_on_hand", 0.0))
        - float(inventory.get("quantity_allocated", 0.0)),
    )
    shortage = max(0.0, float(inventory.get("reorder_point", 0.0)) - available_material)
    component_order_impacts = estimate_order_impact(
        line_orders,
        line_id,
        risk_score,
    )
    if weighted_margin is not None:
        remaining_units = lost_units
        for order_impact in component_order_impacts:
            row = line_orders.loc[
                line_orders["order_id"].astype(str) == order_impact["order_id"]
            ]
            quantity = float(_column(row, "quantity").iloc[0]) if not row.empty else 0.0
            exposed_units = min(quantity, remaining_units)
            remaining_units -= exposed_units
            margin = float(_column(row, "unit_margin_usd").iloc[0]) if not row.empty else 0.0
            order_impact["exposed_units"] = round(exposed_units, 1)
            order_impact["potential_production_value_at_risk"] = round(
                exposed_units * margin, 2
            )
            order_impact["expected_exposure"] = round(
                order_impact["potential_production_value_at_risk"]
                * disruption_probability,
                2,
            )
    affected = [
        item for item in component_order_impacts if item.get("exposed_units", 0) > 0
    ]
    now = pd.Timestamp.now(tz="UTC")
    for item in affected:
        row = line_orders.loc[
            line_orders["order_id"].astype(str) == item["order_id"]
        ]
        due = pd.to_datetime(row["due_at"].iloc[0], utc=True, errors="coerce")
        delivery_at_risk = bool(
            not pd.isna(due)
            and (due - now).total_seconds() / 3600.0 <= projected_recovery_hours
        )
        late_penalty = (
            float(_column(row, "late_penalty_usd").iloc[0])
            if delivery_at_risk
            else 0.0
        )
        item["delivery_at_risk"] = delivery_at_risk
        item["late_penalty_exposure"] = round(late_penalty, 2)
        item["estimated_financial_impact"] = round(
            float(item["potential_production_value_at_risk"]) + late_penalty, 2
        )
        item["expected_exposure"] = round(
            item["estimated_financial_impact"] * disruption_probability, 2
        )
    potential_exposure = (
        sum(float(item["estimated_financial_impact"]) for item in affected)
        if weighted_margin is not None
        else None
    )
    expected_exposure = (
        potential_exposure * disruption_probability
        if potential_exposure is not None
        else None
    )
    data_missing = weighted_margin is None

    return {
        "machine_id": machine_id,
        "line_id": line_id,
        "risk_score": int(risk_score),
        "disruption_probability": round(disruption_probability, 4),
        "estimated_downtime_hours": round(estimated_downtime_hours, 2),
        "hourly_target_output": round(target_per_hour, 2),
        "hourly_actual_output": round(actual_per_hour, 2),
        "lost_production_units": round(lost_units, 2),
        "potential_production_value_at_risk": (
            round(potential_value, 2) if potential_value is not None else None
        ),
        "potential_financial_exposure": (
            round(potential_exposure, 2) if potential_exposure is not None else None
        ),
        "expected_financial_exposure": (
            round(expected_exposure, 2) if expected_exposure is not None else None
        ),
        "realized_losses": 0.0,
        "realized_loss_note": "No realized loss is recorded by this scenario estimate.",
        "estimated_recovery_hours": round(projected_recovery_hours, 2),
        "alternative_capacity_units_per_hour": round(alternative_capacity, 2),
        "available_material_quantity": round(available_material, 2),
        "material_shortage_quantity": round(shortage, 2),
        "inventory_shortage_at_reorder_point": shortage > 0,
        "affected_orders": affected,
        "orders_at_delivery_risk": sum(
            item["delivery_at_risk"] for item in affected
        ),
        "currency": "USD",
        "assumptions": [
            "Production records cover a four-hour interval; target/output are divided by four for hourly rates.",
            "Downtime horizon defaults to risk score × 8 hours, bounded to 0.25–8 hours.",
            "Order contribution margin and late penalties are generated demonstration inputs, not verified accounting values.",
            "Expected exposure equals potential exposure multiplied by the separately reported model disruption probability.",
            "A production-value estimate is not necessarily a realized or recoverable financial loss.",
            "No financial estimate is returned when order margin inputs are unavailable.",
        ],
        "estimate_incomplete": data_missing,
    }
