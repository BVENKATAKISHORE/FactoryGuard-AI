"""Isolation Forest anomaly scoring for generated production readings."""

import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline

ANOMALY_FEATURES = [
    "cycle_time_minutes",
    "scrap_rate",
    "vibration_mm_s",
    "temperature_c",
    "downtime_minutes",
]


def detect_anomalies(frame: pd.DataFrame) -> list[dict]:
    required = set(ANOMALY_FEATURES + ["machine_id", "timestamp"])
    missing = required.difference(frame.columns)
    if missing:
        raise ValueError(f"Production data is missing columns: {', '.join(sorted(missing))}")
    if len(frame) < 10:
        return []

    model = Pipeline(
        [
            ("imputer", SimpleImputer(strategy="median")),
            (
                "detector",
                IsolationForest(
                    n_estimators=120,
                    contamination="auto",
                    random_state=42,
                ),
            ),
        ]
    )
    values = frame[ANOMALY_FEATURES]
    model.fit(values)
    detector = model.named_steps["detector"]
    raw_scores = -detector.score_samples(model.named_steps["imputer"].transform(values))
    anomaly_flags = detector.predict(model.named_steps["imputer"].transform(values)) == -1
    ranked_scores = pd.Series(raw_scores).rank(pct=True).to_numpy() * 100.0

    scored = frame[["machine_id", "timestamp"]].copy()
    scored["anomaly_score"] = ranked_scores
    scored["is_anomaly"] = anomaly_flags
    latest = (
        scored.sort_values("timestamp")
        .groupby("machine_id", as_index=False, group_keys=False)
        .tail(1)
    )
    return [
        {
            "machine_id": str(row.machine_id),
            "anomaly_score": round(float(row.anomaly_score), 1),
            "is_anomaly": bool(row.is_anomaly),
            "timestamp": str(row.timestamp),
        }
        for row in latest.itertuples(index=False)
    ]
