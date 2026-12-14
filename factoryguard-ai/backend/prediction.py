"""Synthetic-data disruption prediction with separately reported business risk."""

from typing import Any

import pandas as pd

from backend.anomaly_detection import detect_anomalies
from backend.model_training import BASE_FEATURES, engineer_features, load_or_train
from backend.risk_engine import assess_business_risk


def _latest_per_machine(frame: pd.DataFrame) -> pd.DataFrame:
    return (
        frame.sort_values("timestamp")
        .groupby("machine_id", as_index=False, group_keys=False)
        .tail(1)
        .sort_values("machine_id")
    )


def predict_disruptions(frame: pd.DataFrame) -> list[dict[str, Any]]:
    """Score each latest machine record with ML probability and business risk."""
    required = set(
        [feature for feature in BASE_FEATURES if feature != "production_deviation_pct"]
        + [
            "target_output",
            "actual_output",
            "disruption_next_shift",
            "machine_id",
            "line_id",
            "timestamp",
        ]
    )
    missing = required.difference(frame.columns)
    if missing:
        raise ValueError(f"Production data is missing columns: {', '.join(sorted(missing))}")
    if frame.empty:
        return []

    ordered = frame.copy()
    ordered["timestamp"] = pd.to_datetime(ordered["timestamp"], utc=True, errors="coerce")
    ordered = ordered.loc[ordered["timestamp"].notna()].sort_values("timestamp").reset_index(drop=True)
    latest = _latest_per_machine(ordered)
    featured = engineer_features(ordered)
    latest_features = engineer_features(latest)
    artifact = load_or_train(ordered)
    model = artifact["model"]
    probability_values = model.predict_proba(latest_features[BASE_FEATURES])
    class_positions = list(model.named_steps["classifier"].classes_)
    positive_position = class_positions.index(1)
    anomaly_by_machine = {
        item["machine_id"]: item for item in detect_anomalies(featured)
    }

    results = []
    for position, (_, row) in enumerate(latest_features.iterrows()):
        model_probability = float(probability_values[position][positive_position])
        anomaly = anomaly_by_machine.get(str(row["machine_id"]), {})
        business = assess_business_risk(
            row,
            disruption_probability=model_probability,
            anomaly_score=float(anomaly.get("anomaly_score", 0.0)),
            order_priority=row.get("highest_order_priority", "standard"),
        )
        results.append(
            {
                "machine_id": str(row["machine_id"]),
                "line_id": str(row["line_id"]),
                "disruption_probability": round(model_probability, 4),
                "risk_score": business["risk_score"],
                "risk_level": business["risk_level"],
                "risk_severity": business["severity"],
                "contributing_factors": business["contributing_factors"],
                "reasons": business["reasons"],
                "anomaly_score": round(float(anomaly.get("anomaly_score", 0.0)), 1),
                "is_anomaly": bool(anomaly.get("is_anomaly", False)),
                "timestamp": row["timestamp"].isoformat(),
                "model_trained_at": artifact["trained_at"],
                "training_rows": artifact["training_rows"],
                "is_synthetic": True,
            }
        )
    return sorted(results, key=lambda item: item["risk_score"], reverse=True)
