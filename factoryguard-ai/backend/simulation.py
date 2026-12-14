"""Non-mutating multi-scenario analysis for management decisions."""

from typing import Any

from backend.impact_analysis import estimate_business_impact, estimate_line_impact

DEMO_RISK_FACTORS = {
    "preventive_maintenance": 0.65,
    "production_rescheduling": 0.78,
}


def simulate_scenarios(
    machine: dict[str, Any],
    production,
    orders,
    inventory: dict[str, Any],
    assessment: dict[str, Any],
    disruption_type: str = "current_risk",
) -> dict[str, Any]:
    if disruption_type not in {"current_risk", "machine_failure"}:
        raise ValueError("disruption_type must be current_risk or machine_failure.")

    baseline_risk = (
        100 if disruption_type == "machine_failure" else int(assessment["risk_score"])
    )
    baseline_downtime = (
        8.0
        if disruption_type == "machine_failure"
        else max(0.25, min(8.0, baseline_risk / 100.0 * 8.0))
    )
    machine_id = str(machine["machine_id"])
    line_id = str(machine["line_id"])
    alternatives = production.loc[
        (production["line_id"].astype(str) == line_id)
        & (production["machine_id"].astype(str) != machine_id)
    ].sort_values("timestamp")
    latest_alternatives = (
        alternatives.groupby("machine_id", as_index=False, group_keys=False).tail(1)
    )
    alternative_capacity = float(
        max(
            0.0,
            sum(
                max(
                    0.0,
                    float(row.target_output) / 4.0 - float(row.actual_output) / 4.0,
                )
                for row in latest_alternatives.itertuples(index=False)
            ),
        )
    )
    machine_target_rate = float(machine.get("planned_output_per_hour", 0.0))
    alternative_feasible = alternative_capacity > 0.0 and machine_target_rate > 0.0
    available_inventory = max(
        0.0,
        float(inventory.get("quantity_on_hand", 0.0))
        - float(inventory.get("quantity_allocated", 0.0)),
    )

    definitions = [
        {
            "scenario_name": "A — No intervention",
            "action": "no_action",
            "risk_factor": 1.0,
            "downtime_factor": 1.0,
            "feasible": True,
            "cost": None,
            "assumption": "Observed risk continues; failure scenario assumes an 8-hour outage.",
        },
        {
            "scenario_name": "B — Preventive maintenance",
            "action": "preventive_maintenance",
            "risk_factor": DEMO_RISK_FACTORS["preventive_maintenance"],
            "downtime_factor": DEMO_RISK_FACTORS["preventive_maintenance"],
            "feasible": True,
            "cost": None,
            "assumption": "Illustrative 35% risk/outage reduction; maintenance cost is unavailable.",
        },
        {
            "scenario_name": "C — Production rescheduling",
            "action": "production_rescheduling",
            "risk_factor": DEMO_RISK_FACTORS["production_rescheduling"],
            "downtime_factor": DEMO_RISK_FACTORS["production_rescheduling"],
            "feasible": len(orders) > 0,
            "cost": None,
            "assumption": "Illustrative 22% exposure reduction; the plan requires planner approval.",
        },
        {
            "scenario_name": "D — Alternative machine utilization",
            "action": "alternative_machine_utilization",
            "risk_factor": 1.0,
            "downtime_factor": (
                max(0.0, 1.0 - min(1.0, alternative_capacity / machine_target_rate))
                if alternative_feasible
                else 1.0
            ),
            "feasible": alternative_feasible,
            "cost": None,
            "assumption": (
                f"Measured spare line capacity: {alternative_capacity:.2f} units/hour; "
                "transfer assumes qualified equipment and compatible material."
            ),
        },
    ]

    scenarios = []
    for definition in definitions:
        adjusted_score = int(round(baseline_risk * definition["risk_factor"]))
        adjusted_downtime = baseline_downtime * definition["downtime_factor"]
        outcome = estimate_business_impact(
            machine=machine,
            production=production,
            orders=orders,
            inventory=inventory,
            risk_score=adjusted_score,
            disruption_probability=float(assessment["disruption_probability"])
            * definition["risk_factor"],
            estimated_downtime_hours=adjusted_downtime,
        )
        scenarios.append(
            {
                **definition,
                "risk_score": adjusted_score,
                "estimated_downtime_hours": round(adjusted_downtime, 2),
                "potential_financial_exposure": outcome["potential_financial_exposure"],
                "expected_financial_exposure": outcome["expected_financial_exposure"],
                "lost_production_units": outcome["lost_production_units"],
                "delivery_orders_at_risk": outcome["orders_at_delivery_risk"],
                "estimated_recovery_hours": outcome["estimated_recovery_hours"],
                "alternative_capacity_units_per_hour": alternative_capacity,
                "available_inventory_quantity": available_inventory,
                "affected_orders": outcome["affected_orders"],
                "currency": outcome["currency"],
                "assumptions": [
                    definition["assumption"],
                    *outcome["assumptions"],
                ],
            }
        )

    feasible = [scenario for scenario in scenarios if scenario["feasible"]]
    best = min(
        feasible,
        key=lambda scenario: (
            float("inf")
            if scenario["expected_financial_exposure"] is None
            else scenario["expected_financial_exposure"]
        ),
    )
    return {
        "machine_id": machine_id,
        "disruption_type": disruption_type,
        "recommended_scenario": best["scenario_name"],
        "scenarios": scenarios,
        "decision_note": (
            "Scenario reductions are illustrative hypotheses, not validated action outcomes. "
            "Obtain operational approval and verify safety/qualification constraints."
        ),
    }


def simulate_action(orders, assessment: dict, action: str) -> dict:
    """Compatibility single-action estimate for callers using the original starter API."""
    action_factors = {
        "no_action": 1.0,
        "planned_maintenance": 0.70,
        "material_expedite": 0.76,
        "quality_inspection": 0.82,
        "cross_train": 0.85,
        "production_rescheduling": 0.78,
    }
    if action not in action_factors:
        raise ValueError(f"Unsupported simulation action: {action}")
    baseline_score = int(assessment["risk_score"])
    simulated_score = int(round(baseline_score * action_factors[action]))
    line_id = str(assessment["line_id"])
    machine_id = str(assessment["machine_id"])
    baseline = estimate_line_impact(orders, line_id, machine_id, baseline_score)
    simulated = estimate_line_impact(orders, line_id, machine_id, simulated_score)
    return {
        "machine_id": machine_id,
        "action": action,
        "baseline_risk_score": baseline_score,
        "simulated_risk_score": simulated_score,
        "baseline_impact": round(
            sum(row["estimated_financial_impact"] for row in baseline), 2
        ),
        "simulated_impact": round(
            sum(row["estimated_financial_impact"] for row in simulated), 2
        ),
        "currency": "USD",
        "assumptions": (
            "Compatibility estimate only. Scenario factors are illustrative and "
            "must be reviewed by management."
        ),
    }
