"""Alert lifecycle, role assignment, deduplication, and escalation history."""

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from backend.models import Alert


def _fingerprint(alert_type: str, machine_id: str, timestamp: str) -> str:
    bucket = str(timestamp)[:13]
    return hashlib.sha256(
        f"{alert_type}:{machine_id}:{bucket}".encode("utf-8")
    ).hexdigest()


def build_alert_candidates(
    machines: list[dict[str, Any]],
    predictions: list[dict[str, Any]],
    anomalies: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    prediction_map = {item["machine_id"]: item for item in predictions}
    anomaly_map = {item["machine_id"]: item for item in anomalies}
    candidates = []
    now = datetime.now(timezone.utc).isoformat()
    for machine in machines:
        machine_id = str(machine["machine_id"])
        risk = prediction_map.get(machine_id)
        if risk is None:
            continue

        def add(alert_type: str, severity: str, description: str, department: str, role: str, evidence: list[str], action: str) -> None:
            candidates.append(
                {
                    "fingerprint": _fingerprint(
                        alert_type, machine_id, str(machine.get("timestamp") or now)
                    ),
                    "machine_id": machine_id,
                    "line_id": str(machine["line_id"]),
                    "alert_type": alert_type,
                    "severity": severity,
                    "description": description,
                    "evidence": evidence,
                    "recommended_action": action,
                    "assigned_department": department,
                    "assigned_role": role,
                    "risk_score": int(risk["risk_score"]),
                }
            )

        anomaly = anomaly_map.get(machine_id, {})
        if int(risk["risk_score"]) >= 60:
            assigned_role = (
                "ceo" if int(risk["risk_score"]) >= 85 else "plant_manager"
            )
            add(
                "machine_failure_risk",
                "CRITICAL" if risk["risk_severity"] == "critical" else "HIGH",
                f"Elevated disruption risk for {machine_id} on {machine['line_id']}.",
                "Plant Leadership",
                assigned_role,
                risk["reasons"],
                "Review machine condition, customer exposure, and the ranked response options.",
            )
        if float(machine.get("temperature_c") or 0.0) >= 82.0:
            add(
                "temperature_anomaly",
                "HIGH" if float(machine["temperature_c"]) >= 88 else "MEDIUM",
                f"Temperature signal is elevated on {machine_id}.",
                "Maintenance",
                "maintenance_supervisor",
                [f"Observed temperature: {float(machine['temperature_c']):.1f} °C"],
                "Verify the reading and request a qualified equipment inspection.",
            )
        if float(machine.get("vibration_mm_s") or 0.0) >= 2.4:
            add(
                "vibration_anomaly",
                "HIGH" if float(machine["vibration_mm_s"]) >= 3.0 else "MEDIUM",
                f"Vibration signal is elevated on {machine_id}.",
                "Maintenance",
                "maintenance_supervisor",
                [f"Observed vibration: {float(machine['vibration_mm_s']):.2f} mm/s"],
                "Review the vibration trend and maintenance history.",
            )
        if float(machine.get("downtime_minutes") or 0.0) >= 30:
            add(
                "production_slowdown",
                "HIGH" if float(machine["downtime_minutes"]) >= 45 else "MEDIUM",
                f"Production interruption is elevated on {machine_id}.",
                "Plant Operations",
                "plant_manager",
                [f"Latest interval downtime: {float(machine['downtime_minutes']):.0f} minutes"],
                "Review downtime reason codes and agree an authorized recovery plan.",
            )
        if float(machine.get("scrap_rate") or 0.0) >= 0.055:
            add(
                "quality_deviation",
                "HIGH" if float(machine["scrap_rate"]) >= 0.075 else "MEDIUM",
                f"Scrap rate is elevated for output from {machine_id}.",
                "Quality",
                "plant_manager",
                [f"Observed scrap rate: {float(machine['scrap_rate']):.1%}"],
                "Quality to verify sampling and consider containment of suspect output.",
            )
        if (
            float(machine.get("available_quantity") or 0.0)
            < float(machine.get("reorder_point") or 0.0)
        ):
            add(
                "inventory_shortage",
                "HIGH" if float(machine.get("available_quantity") or 0.0) <= 0 else "MEDIUM",
                f"Material availability is below the reorder point for {machine_id}.",
                "Planning and Procurement",
                "planner",
                [
                    f"Available: {machine.get('available_quantity')}",
                    f"Reorder point: {machine.get('reorder_point')}",
                ],
                "Verify allocations, supplier lead time, and feasible alternatives.",
            )
        if bool(machine.get("maintenance_due")):
            add(
                "overdue_maintenance",
                "HIGH",
                f"Preventive maintenance is marked due for {machine_id}.",
                "Maintenance",
                "maintenance_supervisor",
                [f"Work order status: {machine.get('work_order_status')}"],
                "Review the work order and schedule qualified maintenance.",
            )
        if anomaly and anomaly.get("is_anomaly") and int(risk["risk_score"]) < 60:
            add(
                "machine_anomaly",
                "MEDIUM",
                f"Unusual combined operating readings were detected for {machine_id}.",
                "Maintenance",
                "maintenance_supervisor",
                anomaly.get("evidence", []),
                "Review the signal with maintenance before taking operational action.",
            )
    return candidates


def create_alerts(
    db: Session,
    assessments: list[dict],
    machines: list[dict] | None = None,
    anomalies: list[dict] | None = None,
) -> list[Alert]:
    machine_rows = machines or []
    anomaly_rows = anomalies or []
    candidates = build_alert_candidates(machine_rows, assessments, anomaly_rows)
    created: list[Alert] = []
    for candidate in candidates:
        existing = (
            db.query(Alert)
            .filter(Alert.fingerprint == candidate["fingerprint"])
            .first()
        )
        if existing is not None:
            continue
        alert = Alert(
            fingerprint=candidate["fingerprint"],
            machine_id=candidate["machine_id"],
            line_id=candidate["line_id"],
            alert_type=candidate["alert_type"],
            severity=candidate["severity"],
            description=candidate["description"],
            evidence_json=json.dumps(candidate["evidence"], sort_keys=True),
            recommended_action=candidate["recommended_action"],
            assigned_department=candidate["assigned_department"],
            assigned_role=candidate["assigned_role"],
            risk_score=candidate["risk_score"],
        )
        db.add(alert)
        created.append(alert)
    if created:
        db.commit()
        for alert in created:
            db.refresh(alert)
    return created


def transition_alert(
    db: Session,
    alert: Alert,
    username: str,
    new_status: str,
) -> Alert:
    allowed = {
        "OPEN": {"ACKNOWLEDGED"},
        "ACKNOWLEDGED": {"IN_PROGRESS", "RESOLVED"},
        "IN_PROGRESS": {"RESOLVED"},
        "RESOLVED": set(),
    }
    if new_status not in allowed.get(alert.status, set()):
        raise ValueError(f"Alert cannot transition from {alert.status} to {new_status}.")
    now = datetime.now(timezone.utc)
    alert.status = new_status
    alert.updated_at = now
    if new_status == "ACKNOWLEDGED":
        alert.acknowledged_by = username
        alert.acknowledged_at = now
    if new_status == "RESOLVED":
        alert.resolved_by = username
        alert.resolved_at = now
    db.commit()
    db.refresh(alert)
    return alert


def escalate_alert(db: Session, alert: Alert) -> Alert:
    escalation = {
        "maintenance_supervisor": "plant_manager",
        "maintenance": "plant_manager",
        "supervisor": "plant_manager",
        "planner": "plant_manager",
        "plant_manager": "ceo",
        "executive": "ceo",
    }
    next_role = escalation.get(alert.assigned_role)
    if next_role is None:
        raise ValueError("This alert is already at the highest configured escalation role.")
    alert.assigned_role = next_role
    alert.escalation_count += 1
    alert.last_escalated_at = datetime.now(timezone.utc)
    alert.updated_at = alert.last_escalated_at
    db.commit()
    db.refresh(alert)
    return alert
