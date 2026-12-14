"""Application use cases assembled from validated synthetic operational datasets."""

import json
from typing import Any

import pandas as pd
from sqlalchemy.orm import Session

from backend.anomaly_detection import detect_anomalies
from backend.config import DATA_DIR
from backend.data_quality import preprocess_production
from backend.impact_analysis import estimate_business_impact
from backend.model_training import read_evaluation_report
from backend.models import (
    Alert,
    AuditLog,
    CustomerOrder,
    InventoryItem,
    Machine,
    MaintenanceRecord,
    PredictionSnapshot,
    ProductionRecord,
    QualityInspection,
    Recommendation,
    RiskAssessment,
    SimulationResult,
)
from backend.prediction import predict_disruptions
from backend.recommendation import build_recommendations

ALLOWED_DATA_FILES = {
    "machines.csv",
    "production.csv",
    "maintenance.csv",
    "inventory.csv",
    "quality.csv",
    "orders.csv",
}


class DataUnavailableError(RuntimeError):
    """Raised when a generated operational dataset is unavailable or invalid."""


def load_csv(filename: str) -> pd.DataFrame:
    if filename not in ALLOWED_DATA_FILES:
        raise ValueError(f"Dataset {filename!r} is not available.")
    path = (DATA_DIR / filename).resolve()
    if path.parent != DATA_DIR.resolve():
        raise ValueError("Invalid data file name.")
    if not path.is_file():
        raise DataUnavailableError(
            f"Missing {filename}. Run 'python scripts/generate_data.py' from the project root."
        )
    try:
        return pd.read_csv(path)
    except (OSError, pd.errors.ParserError, UnicodeDecodeError) as exc:
        raise DataUnavailableError(f"Could not read {filename}: {exc}") from exc


def load_production(db: Session | None = None) -> pd.DataFrame:
    if db is not None:
        rows = db.query(ProductionRecord).order_by(ProductionRecord.observed_at).all()
        frame = pd.DataFrame(
            [
                {
                    "timestamp": row.observed_at,
                    "machine_id": row.machine_id,
                    "line_id": row.line_id,
                    "target_output": row.target_output,
                    "actual_output": row.actual_output,
                    "downtime_minutes": row.downtime_minutes,
                    "cycle_time_minutes": row.cycle_time_minutes,
                    "scrap_rate": row.scrap_rate,
                    "vibration_mm_s": row.vibration_mm_s,
                    "temperature_c": row.temperature_c,
                    "machine_speed_rpm": row.machine_speed_rpm,
                    "operating_hours": row.operating_hours,
                    "material_shortage": int(row.material_shortage),
                    "staffing_gap": row.staffing_gap,
                    "days_since_maintenance": row.days_since_maintenance,
                    "disruption_next_shift": int(row.disruption_next_shift),
                }
                for row in rows
            ]
        )
        if frame.empty:
            raise DataUnavailableError("No production observations are persisted in SQLite.")
        frame["timestamp"] = pd.to_datetime(frame["timestamp"], utc=True, errors="coerce")
        return frame.sort_values(["timestamp", "machine_id"]).reset_index(drop=True)
    try:
        frame, _ = preprocess_production(load_csv("production.csv"))
    except ValueError as exc:
        raise DataUnavailableError(f"Production data failed validation: {exc}") from exc
    return frame


def _orders_frame(db: Session | None = None) -> pd.DataFrame:
    if db is None:
        return load_csv("orders.csv")
    rows = db.query(CustomerOrder).all()
    return pd.DataFrame(
        [
            {
                "order_id": row.order_id,
                "line_id": row.line_id,
                "product_id": row.product_id,
                "quantity": row.quantity,
                "priority": row.priority,
                "due_at": row.due_at,
                "unit_margin_usd": row.unit_margin_usd,
                "late_penalty_usd": row.late_penalty_usd,
                "status": row.status,
            }
            for row in rows
        ]
    )


def _inventory_frame(db: Session | None = None) -> pd.DataFrame:
    if db is None:
        return load_csv("inventory.csv")
    rows = db.query(InventoryItem).all()
    return pd.DataFrame(
        [
            {
                "material_id": row.material_id,
                "description": row.description,
                "quantity_on_hand": row.quantity_on_hand,
                "quantity_allocated": row.quantity_allocated,
                "reorder_point": row.reorder_point,
                "supplier_lead_time_days": row.supplier_lead_time_days,
                "unit_cost_usd": row.unit_cost_usd,
            }
            for row in rows
        ]
    )


def get_predictions(db: Session | None = None) -> list[dict[str, Any]]:
    production = load_production(db)
    priority = (
        _orders_frame(db)
        .assign(priority_order=lambda frame: frame["priority"].map(
            {"urgent": 3, "high": 2, "standard": 1}
        ).fillna(1))
        .groupby("line_id")["priority_order"]
        .max()
        .map({3: "urgent", 2: "high", 1: "standard"})
        .to_dict()
    )
    production["highest_order_priority"] = production["line_id"].map(priority).fillna("standard")
    return predict_disruptions(production)


def get_anomaly_results(db: Session | None = None) -> list[dict[str, Any]]:
    frame = load_production(db)
    anomaly_rows = detect_anomalies(frame)
    latest = (
        frame.sort_values("timestamp")
        .groupby("machine_id", as_index=False, group_keys=False)
        .tail(1)
        .set_index("machine_id")
    )
    for anomaly in anomaly_rows:
        row = latest.loc[anomaly["machine_id"]]
        anomaly["line_id"] = str(row["line_id"])
        anomaly["temperature_c"] = float(row["temperature_c"])
        anomaly["vibration_mm_s"] = float(row["vibration_mm_s"])
        anomaly["scrap_rate"] = float(row["scrap_rate"])
        anomaly["evidence"] = [
            f"Temperature: {row['temperature_c']:.1f} °C",
            f"Vibration: {row['vibration_mm_s']:.2f} mm/s",
            f"Scrap rate: {row['scrap_rate']:.1%}",
        ]
    return sorted(anomaly_rows, key=lambda item: item["anomaly_score"], reverse=True)


def get_machine_status(
    machine_id: str | None = None,
    db: Session | None = None,
    predictions: list[dict[str, Any]] | None = None,
    anomaly_results: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    if db is None:
        machines = load_csv("machines.csv")
        quality = load_csv("quality.csv")
        maintenance = load_csv("maintenance.csv")
    else:
        machines = pd.DataFrame(
            [
                {
                    "machine_id": row.machine_id,
                    "line_id": row.line_id,
                    "machine_type": row.machine_type,
                    "material_id": row.material_id,
                    "criticality": row.criticality,
                    "rated_speed_rpm": row.rated_speed_rpm,
                    "state": row.state,
                    "planned_output_per_hour": row.planned_output_per_hour,
                }
                for row in db.query(Machine).all()
            ]
        )
        quality = pd.DataFrame(
            [
                {
                    "inspection_id": row.inspection_id,
                    "timestamp": row.inspected_at,
                    "machine_id": row.machine_id,
                    "line_id": row.line_id,
                    "inspected_units": row.inspected_units,
                    "defect_count": row.defect_count,
                    "scrap_rate": row.scrap_rate,
                    "status": row.status,
                }
                for row in db.query(QualityInspection).all()
            ]
        )
        maintenance = pd.DataFrame(
            [
                {
                    "machine_id": row.machine_id,
                    "last_service_at": row.last_service_at,
                    "maintenance_due": row.maintenance_due,
                    "work_order_status": row.work_order_status,
                    "days_since_maintenance": row.days_since_maintenance,
                }
                for row in db.query(MaintenanceRecord).all()
            ]
        )
    production = load_production(db)
    if machines.empty:
        raise DataUnavailableError("No machines are persisted in SQLite.")
    quality["timestamp"] = pd.to_datetime(quality["timestamp"], utc=True, errors="coerce")
    latest = (
        production.sort_values("timestamp")
        .groupby("machine_id", as_index=False, group_keys=False)
        .tail(1)
    )
    latest_quality = (
        quality.sort_values("timestamp")
        .groupby("machine_id", as_index=False, group_keys=False)
        .tail(1)
        .rename(
            columns={
                "status": "quality_status",
                "defect_count": "latest_defect_count",
            }
        )
    )
    inventory = _inventory_frame(db)
    inventory["available_quantity"] = (
        pd.to_numeric(inventory["quantity_on_hand"], errors="coerce").fillna(0)
        - pd.to_numeric(inventory["quantity_allocated"], errors="coerce").fillna(0)
    )
    predictions = predictions if predictions is not None else get_predictions(db)
    risk_by_machine = {item["machine_id"]: item for item in predictions}
    anomaly_results = (
        anomaly_results
        if anomaly_results is not None
        else get_anomaly_results(db)
    )
    anomalies = {item["machine_id"]: item for item in anomaly_results}
    status = machines.merge(
        latest[
            [
                "machine_id",
                "timestamp",
                "actual_output",
                "target_output",
                "downtime_minutes",
                "scrap_rate",
                "vibration_mm_s",
                "temperature_c",
                "machine_speed_rpm",
                "operating_hours",
                "material_shortage",
                "staffing_gap",
                "days_since_maintenance",
            ]
        ],
        on="machine_id",
        how="left",
    )
    status = status.merge(
        inventory[
            [
                "material_id",
                "available_quantity",
                "reorder_point",
                "supplier_lead_time_days",
                "unit_cost_usd",
            ]
        ],
        on="material_id",
        how="left",
    )
    status = status.merge(
        maintenance[
            [
                "machine_id",
                "last_service_at",
                "maintenance_due",
                "work_order_status",
            ]
        ],
        on="machine_id",
        how="left",
    )
    status = status.merge(
        latest_quality[
            [
                "machine_id",
                "quality_status",
                "latest_defect_count",
                "inspected_units",
            ]
        ],
        on="machine_id",
        how="left",
    )
    if machine_id is not None:
        status = status.loc[status["machine_id"].astype(str) == machine_id]
    results = status.astype(object).where(pd.notna(status), None).to_dict(orient="records")
    for item in results:
        risk = risk_by_machine.get(str(item["machine_id"]), {})
        anomaly = anomalies.get(str(item["machine_id"]), {})
        item["risk_score"] = risk.get("risk_score", 0)
        item["risk_level"] = risk.get("risk_level", "unknown")
        item["risk_severity"] = risk.get("risk_severity", "unknown")
        item["disruption_probability"] = risk.get("disruption_probability", 0.0)
        item["risk_reasons"] = risk.get("reasons", [])
        item["anomaly_score"] = anomaly.get("anomaly_score", 0.0)
        item["is_anomaly"] = anomaly.get("is_anomaly", False)
        item["timestamp"] = str(item.get("timestamp", ""))
    return results


def get_impact_result(
    machine_id: str,
    risk: dict[str, Any] | None = None,
    db: Session | None = None,
    estimated_downtime_hours: float | None = None,
) -> dict[str, Any]:
    machine = next(
        (
            item
            for item in get_machine_status(machine_id, db=db)
            if item["machine_id"] == machine_id
        ),
        None,
    )
    if machine is None:
        raise KeyError(f"Machine {machine_id} was not found.")
    if risk is None:
        risk = next(
            (item for item in get_predictions(db) if item["machine_id"] == machine_id),
            None,
        )
    if risk is None:
        raise KeyError(f"No risk assessment is available for machine {machine_id}.")
    inventory = _inventory_frame(db)
    material = inventory.loc[inventory["material_id"].astype(str) == str(machine["material_id"])]
    inventory_row = material.iloc[0].to_dict() if not material.empty else {}
    return estimate_business_impact(
        machine=machine,
        production=load_production(db),
        orders=_orders_frame(db),
        inventory=inventory_row,
        risk_score=int(risk["risk_score"]),
        disruption_probability=float(risk["disruption_probability"]),
        estimated_downtime_hours=estimated_downtime_hours,
    )


def get_impact_results(db: Session | None = None) -> list[dict[str, Any]]:
    risks = get_predictions(db)
    anomalies = get_anomaly_results(db)
    machines = get_machine_status(
        db=db,
        predictions=risks,
        anomaly_results=anomalies,
    )
    risk_by_id = {item["machine_id"]: item for item in risks}
    production = load_production(db)
    orders = _orders_frame(db)
    inventory = _inventory_frame(db)
    results = []
    for machine in machines:
        material = inventory.loc[
            inventory["material_id"].astype(str) == str(machine["material_id"])
        ]
        results.append(
            estimate_business_impact(
                machine=machine,
                production=production,
                orders=orders,
                inventory=material.iloc[0].to_dict() if not material.empty else {},
                risk_score=int(risk_by_id[machine["machine_id"]]["risk_score"]),
                disruption_probability=float(
                    risk_by_id[machine["machine_id"]]["disruption_probability"]
                ),
            )
        )
    return results


def get_recommendation_results(
    machine_id: str | None = None,
    db: Session | None = None,
) -> list[dict[str, Any]]:
    predictions_list = get_predictions(db)
    anomalies = get_anomaly_results(db)
    machines = get_machine_status(
        db=db,
        predictions=predictions_list,
        anomaly_results=anomalies,
    )
    predictions = {item["machine_id"]: item for item in predictions_list}
    orders_data = _orders_frame(db)
    production = load_production(db)
    inventory_data = _inventory_frame(db)
    if db is None:
        maintenance_data = load_csv("maintenance.csv")
    else:
        maintenance_data = pd.DataFrame(
            [
                {
                    "machine_id": row.machine_id,
                    "maintenance_due": row.maintenance_due,
                    "days_since_maintenance": row.days_since_maintenance,
                    "work_order_status": row.work_order_status,
                }
                for row in db.query(MaintenanceRecord).all()
            ]
        )
    recommendations = []
    for machine in machines:
        if machine_id is not None and machine["machine_id"] != machine_id:
            continue
        machine_orders = orders_data.loc[
            orders_data["line_id"].astype(str) == str(machine["line_id"])
        ].to_dict(orient="records")
        maintenance = maintenance_data.loc[
            maintenance_data["machine_id"].astype(str) == str(machine["machine_id"])
        ]
        inventory = inventory_data.loc[
            inventory_data["material_id"].astype(str) == str(machine["material_id"])
        ]
        risk = predictions[machine["machine_id"]]
        impact = estimate_business_impact(
            machine=machine,
            production=production,
            orders=orders_data,
            inventory=inventory.iloc[0].to_dict() if not inventory.empty else {},
            risk_score=int(risk["risk_score"]),
            disruption_probability=float(risk["disruption_probability"]),
        )
        reading = production.loc[
            production["machine_id"].astype(str) == str(machine["machine_id"])
        ].sort_values("timestamp").iloc[-1].to_dict()
        results = build_recommendations(
            machine=machine,
            reading=reading,
            maintenance=maintenance.iloc[0].to_dict() if not maintenance.empty else {},
            inventory=inventory.iloc[0].to_dict() if not inventory.empty else {},
            orders=machine_orders,
            risk=risk,
            impact=impact,
        )
        recommendations.extend(results)
    return recommendations


def persist_prediction_snapshots(db: Session, assessments: list[dict[str, Any]]) -> None:
    for item in assessments:
        db.add(
            PredictionSnapshot(
                machine_id=item["machine_id"],
                disruption_probability=item["disruption_probability"],
                risk_score=item["risk_score"],
                risk_level=item["risk_level"],
                model_version="random-forest-synthetic-v1",
                evidence_json=json.dumps(
                    {
                        "contributing_factors": item["contributing_factors"],
                        "anomaly_score": item["anomaly_score"],
                        "model_trained_at": item["model_trained_at"],
                        "training_rows": item["training_rows"],
                    },
                    sort_keys=True,
                ),
            )
        )
        db.add(
            RiskAssessment(
                machine_id=item["machine_id"],
                overall_score=item["risk_score"],
                category=item["risk_level"],
                factors_json=json.dumps(item["contributing_factors"], sort_keys=True),
            )
        )
    db.commit()


def get_dashboard_summary(db: Session) -> dict[str, Any]:
    predictions_list = get_predictions(db)
    anomaly_results = get_anomaly_results(db)
    machines = get_machine_status(
        db=db,
        predictions=predictions_list,
        anomaly_results=anomaly_results,
    )
    production = load_production(db)
    predictions = {item["machine_id"]: item for item in predictions_list}
    target_total = float(pd.to_numeric(production["target_output"], errors="coerce").fillna(0).sum())
    actual_total = float(pd.to_numeric(production["actual_output"], errors="coerce").fillna(0).sum())
    attainment = actual_total / target_total * 100.0 if target_total else 0.0
    orders = _orders_frame(db)
    inventory = _inventory_frame(db)
    impacts = []
    for machine in machines:
        material = inventory.loc[
            inventory["material_id"].astype(str) == str(machine["material_id"])
        ]
        impacts.append(
            estimate_business_impact(
                machine=machine,
                production=production,
                orders=orders,
                inventory=material.iloc[0].to_dict() if not material.empty else {},
                risk_score=int(predictions[machine["machine_id"]]["risk_score"]),
                disruption_probability=float(
                    predictions[machine["machine_id"]]["disruption_probability"]
                ),
            )
        )
    latest = production["timestamp"].max() if not production.empty else None
    quality = load_csv("quality.csv")
    risk_count = sum(item["risk_level"] == "high" for item in predictions.values())
    return {
        "machine_count": len(machines),
        "healthy_machines": sum(
            item["risk_level"] == "low" and not item["is_anomaly"] for item in machines
        ),
        "machines_at_risk": risk_count,
        "active_disruptions": sum(item["risk_severity"] == "critical" for item in machines),
        "average_output_attainment_pct": round(attainment, 1),
        "open_alerts": db.query(Alert).filter(Alert.status.in_(["OPEN", "IN_PROGRESS"])).count(),
        "critical_alerts": db.query(Alert).filter(Alert.severity == "CRITICAL", Alert.status != "RESOLVED").count(),
        "estimated_financial_exposure": round(
            sum(float(item["expected_financial_exposure"] or 0.0) for item in impacts),
            2,
        ),
        "orders_at_risk": sum(item["orders_at_delivery_risk"] for item in impacts),
        "average_scrap_rate": round(
            float(pd.to_numeric(quality["scrap_rate"], errors="coerce").mean() or 0.0), 4
        ),
        "latest_data_at": latest.isoformat() if latest is not None and not pd.isna(latest) else None,
        "data_is_synthetic": True,
    }


def save_recommendations(
    db: Session,
    recommendations: list[dict[str, Any]],
    created_by: str,
) -> list[Recommendation]:
    records = []
    for item in recommendations:
        record = Recommendation(
            machine_id=item["machine_id"],
            action=item["action"],
            problem_identified=item["problem_identified"],
            evidence_json=json.dumps(item["supporting_evidence"]),
            root_cause_hypothesis=item["root_cause_hypothesis"],
            priority=item["priority"],
            responsible_department=item["responsible_department"],
            expected_benefit=item["expected_operational_benefit"],
            estimated_cost_usd=item["estimated_intervention_cost_usd"],
            approval_required=item["approval_required"],
            approval_status=item["approval_status"],
            status=item["status"],
            created_by=created_by,
        )
        db.add(record)
        records.append(record)
    db.flush()
    db.commit()
    for record in records:
        db.refresh(record)
    return records


def report_data(report_type: str, db: Session) -> pd.DataFrame:
    allowed = {
        "machines": lambda: pd.DataFrame(get_machine_status(db=db)),
        "production": lambda: load_production(db),
        "risks": lambda: pd.DataFrame(get_predictions(db)),
        "maintenance": lambda: pd.DataFrame(
            [
                {
                    "maintenance_id": row.maintenance_id,
                    "machine_id": row.machine_id,
                    "last_service_at": row.last_service_at.isoformat(),
                    "days_since_maintenance": row.days_since_maintenance,
                    "service_type": row.service_type,
                    "maintenance_due": row.maintenance_due,
                    "work_order_status": row.work_order_status,
                }
                for row in db.query(MaintenanceRecord).all()
            ]
        ),
        "inventory": lambda: _inventory_frame(db),
        "quality": lambda: pd.DataFrame(
            [
                {
                    "inspection_id": row.inspection_id,
                    "machine_id": row.machine_id,
                    "line_id": row.line_id,
                    "timestamp": row.inspected_at.isoformat(),
                    "inspected_units": row.inspected_units,
                    "defect_count": row.defect_count,
                    "scrap_rate": row.scrap_rate,
                    "status": row.status,
                }
                for row in db.query(QualityInspection).all()
            ]
        ),
        "impact": lambda: pd.DataFrame(get_impact_results(db)),
        "orders": lambda: _orders_frame(db),
        "alerts": lambda: pd.DataFrame(
            [
                {
                    "alert_id": row.id,
                    "machine_id": row.machine_id,
                    "line_id": row.line_id,
                    "type": row.alert_type,
                    "severity": row.severity,
                    "description": row.description,
                    "status": row.status,
                    "department": row.assigned_department,
                    "created_at": row.created_at.isoformat(),
                }
                for row in db.query(Alert).order_by(Alert.created_at.desc()).all()
            ]
        ),
        "recommendations": lambda: pd.DataFrame(get_recommendation_results(db=db)),
        "simulations": lambda: pd.DataFrame(
            [
                {
                    "id": row.id,
                    "machine_id": row.machine_id,
                    "scenario": row.scenario_name,
                    "action": row.action,
                    "created_by": row.created_by,
                    "created_at": row.created_at.isoformat(),
                    "outcome": row.outcome_json,
                }
                for row in db.query(SimulationResult).order_by(SimulationResult.created_at.desc()).all()
            ]
        ),
        "audit": lambda: pd.DataFrame(
            [
                {
                    "actor": row.actor_username,
                    "action": row.action,
                    "target_type": row.target_type,
                    "target_id": row.target_id,
                    "details": row.details_json,
                    "created_at": row.created_at.isoformat(),
                }
                for row in db.query(AuditLog).order_by(AuditLog.created_at.desc()).all()
            ]
        ),
    }
    if report_type not in allowed:
        raise ValueError(f"Unsupported report type: {report_type}")
    return allowed[report_type]()


def model_evaluation() -> dict[str, Any]:
    return read_evaluation_report()
