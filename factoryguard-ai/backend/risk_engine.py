"""Transparent risk scoring that separates model probability from business risk."""

import math
from typing import Any


def _number(row: Any, field: str, default: float = 0.0) -> float:
    value = row.get(field, default) if hasattr(row, "get") else default
    try:
        result = float(value)
    except (TypeError, ValueError):
        return default
    return result if math.isfinite(result) else default


def _bounded(value: float) -> float:
    return max(0.0, min(100.0, value))


def assess_operational_risk(row: Any) -> dict[str, Any]:
    """Compatibility rule score for operational factors without an ML signal."""
    assessment = assess_business_risk(row, disruption_probability=0.0)
    return {
        "risk_score": assessment["risk_score"],
        "risk_level": assessment["risk_level"],
        "reasons": assessment["reasons"],
        "contributing_factors": assessment["contributing_factors"],
    }


def assess_business_risk(
    row: Any,
    disruption_probability: float,
    anomaly_score: float = 0.0,
    order_priority: str = "standard",
) -> dict[str, Any]:
    """Combine independent operational exposures with a separately retained ML probability.

    Sensor temperature and vibration are combined as one signal group to reduce
    double-counting correlated equipment symptoms. Model probability is returned
    independently and is not described as an overall business-risk probability.
    """
    probability = _bounded(disruption_probability * 100.0)
    temperature_score = _bounded((_number(row, "temperature_c") - 70.0) / 22.0 * 100.0)
    vibration_score = _bounded((_number(row, "vibration_mm_s") - 1.0) / 2.2 * 100.0)
    sensor_score = max(temperature_score, vibration_score, _bounded(anomaly_score))
    downtime_score = _bounded(_number(row, "downtime_minutes") / 45.0 * 100.0)
    maintenance_score = _bounded(
        max(0.0, _number(row, "days_since_maintenance") - 35.0) / 30.0 * 100.0
    )
    scrap_score = _bounded(_number(row, "scrap_rate") / 0.08 * 100.0)
    material_score = 100.0 if _number(row, "material_shortage") > 0 else 0.0
    priority_scores = {"standard": 15.0, "high": 60.0, "urgent": 100.0}
    priority_score = priority_scores.get(str(order_priority).lower(), 15.0)

    factor_scores = {
        "disruption_model": probability,
        "equipment_sensor_condition": sensor_score,
        "recent_downtime": downtime_score,
        "maintenance_overdue": maintenance_score,
        "quality_deviation": scrap_score,
        "material_shortage": material_score,
        "customer_order_priority": priority_score,
    }
    weights = {
        "disruption_model": 0.25,
        "equipment_sensor_condition": 0.20,
        "recent_downtime": 0.14,
        "maintenance_overdue": 0.10,
        "quality_deviation": 0.11,
        "material_shortage": 0.10,
        "customer_order_priority": 0.10,
    }
    score = int(
        round(sum(factor_scores[name] * weights[name] for name in factor_scores))
    )
    if score >= 70:
        level = "high"
    elif score >= 40:
        level = "medium"
    else:
        level = "low"
    severity = "critical" if score >= 85 else level

    evidence = [
        ("Equipment sensor/anomaly condition", sensor_score, "temperature, vibration, or anomaly score elevated"),
        ("Recent downtime", downtime_score, "recent downtime is elevated"),
        ("Maintenance interval", maintenance_score, "maintenance interval is overdue"),
        ("Quality", scrap_score, "scrap rate is elevated"),
        ("Material", material_score, "material is below the available threshold"),
        ("Order urgency", priority_score, "urgent customer order is exposed"),
        ("ML model", probability, "model estimates increased next-shift disruption likelihood"),
    ]
    contributing = [
        {"factor": name, "signal_score": round(value, 1), "evidence": description}
        for name, value, description in evidence
        if value >= 35
    ]
    contributing.sort(key=lambda item: item["signal_score"], reverse=True)
    reasons = [item["evidence"] for item in contributing[:5]]
    if not reasons:
        reasons = ["No elevated signal in the available operational inputs"]

    return {
        "risk_score": max(0, min(100, score)),
        "risk_level": level,
        "severity": severity,
        "model_probability": round(disruption_probability, 4),
        "contributing_factors": contributing,
        "reasons": reasons,
        "factor_scores": {key: round(value, 1) for key, value in factor_scores.items()},
    }
