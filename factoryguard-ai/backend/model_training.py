"""Chronological ML training, evaluation, and Joblib artifact management."""

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.pipeline import Pipeline

from backend.config import DATA_DIR, MODEL_DIR
from backend.data_quality import preprocess_production

MODEL_PATH = MODEL_DIR / "disruption_model.joblib"
METRICS_PATH = MODEL_DIR / "evaluation.json"
logger = logging.getLogger(__name__)
BASE_FEATURES = [
    "temperature_c",
    "vibration_mm_s",
    "machine_speed_rpm",
    "operating_hours",
    "downtime_minutes",
    "days_since_maintenance",
    "production_deviation_pct",
    "scrap_rate",
    "material_shortage",
    "staffing_gap",
]


def engineer_features(frame: pd.DataFrame) -> pd.DataFrame:
    data = frame.copy()
    target = pd.to_numeric(data["target_output"], errors="coerce").replace(0, np.nan)
    actual = pd.to_numeric(data["actual_output"], errors="coerce")
    data["production_deviation_pct"] = (
        (target - actual) / target * 100.0
    ).clip(lower=-100.0, upper=100.0)
    return data


def create_estimator() -> Pipeline:
    return Pipeline(
        [
            ("imputer", SimpleImputer(strategy="median")),
            (
                "classifier",
                RandomForestClassifier(
                    n_estimators=180,
                    max_depth=9,
                    min_samples_leaf=3,
                    class_weight="balanced",
                    random_state=42,
                    n_jobs=-1,
                ),
            ),
        ]
    )


def _temporal_split(frame: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    timestamps = np.sort(frame["timestamp"].dropna().unique())
    if len(timestamps) < 3:
        raise ValueError("At least three distinct observation timestamps are required.")
    cutoff_index = max(1, min(len(timestamps) - 1, int(len(timestamps) * 0.8)))
    cutoff = timestamps[cutoff_index]
    train = frame.loc[frame["timestamp"] < cutoff]
    test = frame.loc[frame["timestamp"] >= cutoff]
    if train.empty or test.empty:
        raise ValueError("Chronological train/test split produced an empty partition.")
    return train, test


def train_evaluate(frame: pd.DataFrame) -> tuple[Pipeline, dict[str, Any]]:
    processed, processing = preprocess_production(frame)
    featured = engineer_features(processed)
    train, test = _temporal_split(featured)
    if train["disruption_next_shift"].nunique() < 2:
        raise ValueError("Chronological training partition must contain both label classes.")

    evaluation_model = create_estimator()
    evaluation_model.fit(train[BASE_FEATURES], train["disruption_next_shift"].astype(int))
    truth = test["disruption_next_shift"].astype(int)
    predicted = evaluation_model.predict(test[BASE_FEATURES]).astype(int)
    positive_class_index = list(
        evaluation_model.named_steps["classifier"].classes_
    ).index(1)
    probabilities = evaluation_model.predict_proba(test[BASE_FEATURES])[
        :, positive_class_index
    ]
    auc = (
        float(roc_auc_score(truth, probabilities))
        if truth.nunique() == 2
        else None
    )
    metrics = {
        "evaluation_type": "chronological holdout",
        "synthetic_data_only": True,
        "train_rows": int(len(train)),
        "test_rows": int(len(test)),
        "train_start": train["timestamp"].min().isoformat(),
        "train_end": train["timestamp"].max().isoformat(),
        "test_start": test["timestamp"].min().isoformat(),
        "test_end": test["timestamp"].max().isoformat(),
        "accuracy": float(accuracy_score(truth, predicted)),
        "precision": float(precision_score(truth, predicted, zero_division=0)),
        "recall": float(recall_score(truth, predicted, zero_division=0)),
        "f1": float(f1_score(truth, predicted, zero_division=0)),
        "roc_auc": auc,
        "confusion_matrix_labels": [0, 1],
        "confusion_matrix": confusion_matrix(truth, predicted, labels=[0, 1]).tolist(),
        "data_preprocessing": processing,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "warning": "Metrics describe generated synthetic data only; they are not factory performance claims.",
    }

    final_model = create_estimator()
    final_model.fit(
        featured[BASE_FEATURES],
        featured["disruption_next_shift"].astype(int),
    )
    return final_model, metrics


def train_and_save(
    frame: pd.DataFrame | None = None,
    model_path: Path = MODEL_PATH,
    metrics_path: Path = METRICS_PATH,
) -> dict[str, Any]:
    if frame is None:
        dataset = DATA_DIR / "production.csv"
        if not dataset.is_file():
            raise FileNotFoundError(
                "Production dataset is missing; run python scripts/generate_data.py."
            )
        frame = pd.read_csv(dataset)
    model, metrics = train_evaluate(frame)
    model_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(
        {
            "model": model,
            "features": BASE_FEATURES,
            "trained_at": datetime.now(timezone.utc).isoformat(),
            "training_rows": len(frame),
            "synthetic_data_only": True,
        },
        model_path,
    )
    metrics_path.parent.mkdir(parents=True, exist_ok=True)
    metrics_path.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    return metrics


def load_or_train(frame: pd.DataFrame) -> dict[str, Any]:
    if MODEL_PATH.is_file():
        try:
            artifact = joblib.load(MODEL_PATH)
            if artifact.get("features") == BASE_FEATURES:
                return artifact
        except (OSError, EOFError, ValueError, KeyError, TypeError) as exc:
            logger.warning(
                "Could not load the saved model artifact; retraining from current data: %s",
                exc,
            )
    train_and_save(frame)
    return joblib.load(MODEL_PATH)


def read_evaluation_report() -> dict[str, Any]:
    if not METRICS_PATH.is_file():
        return {
            "available": False,
            "message": "Run python scripts/train_model.py to calculate chronological evaluation metrics.",
        }
    return json.loads(METRICS_PATH.read_text(encoding="utf-8"))
