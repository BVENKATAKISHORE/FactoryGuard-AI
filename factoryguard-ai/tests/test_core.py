import pandas as pd
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from backend.alert_engine import transition_alert
from backend.config import DATA_DIR
from backend.data_quality import preprocess_production, validate_datasets
from backend.database import Base, migrate_legacy_alert_table
from backend.impact_analysis import estimate_business_impact
from backend.model_training import train_evaluate
from backend.models import Alert
from backend.risk_engine import assess_operational_risk
from backend.simulation import simulate_action


def test_risk_score_is_bounded_and_explained():
    result = assess_operational_risk(
        {
            "downtime_minutes": 60,
            "scrap_rate": 0.1,
            "material_shortage": 1,
            "staffing_gap": 3,
            "days_since_maintenance": 90,
            "temperature_c": 95,
            "vibration_mm_s": 4,
        }
    )

    assert 0 <= result["risk_score"] <= 100
    assert result["risk_level"] == "medium"
    assert 40 <= result["risk_score"] <= 69
    assert result["reasons"]


def test_no_action_simulation_matches_baseline():
    orders = pd.DataFrame(
        [
            {
                "order_id": "ORD-1",
                "line_id": "LINE-A",
                "quantity": 100,
                "due_at": "2099-01-01T00:00:00Z",
                "unit_margin_usd": 10,
                "late_penalty_usd": 100,
            }
        ]
    )
    assessment = {
        "machine_id": "M-1",
        "line_id": "LINE-A",
        "risk_score": 50,
    }

    result = simulate_action(orders, assessment, "no_action")

    assert result["baseline_risk_score"] == result["simulated_risk_score"]
    assert result["baseline_impact"] == result["simulated_impact"]


def test_preprocessing_normalizes_timezone_and_removes_exact_duplicate():
    row = {
        "timestamp": "2026-01-01T00:00:00Z",
        "machine_id": "M-1",
        "line_id": "LINE-A",
        "target_output": 10,
        "actual_output": 8,
        "downtime_minutes": 0,
        "cycle_time_minutes": 3.0,
        "scrap_rate": 0.01,
        "vibration_mm_s": 1.0,
        "temperature_c": 65.0,
        "machine_speed_rpm": 1200.0,
        "operating_hours": 12.0,
        "material_shortage": 0,
        "staffing_gap": 0,
        "days_since_maintenance": 2.0,
        "disruption_next_shift": 0,
    }

    processed, report = preprocess_production(pd.DataFrame([row, row]))

    assert len(processed) == 1
    assert str(processed["timestamp"].dt.tz) == "UTC"
    assert report["exact_duplicates_removed"] == 1


def test_synthetic_dataset_has_expected_scale_and_both_labels():
    report = validate_datasets(DATA_DIR)

    assert report["machines"] >= 10
    assert report["production_observations"] >= 1000
    assert set(report["production_labels"]) == {0, 1}
    assert report["cross_file_checks"] == "passed"


def test_model_evaluation_uses_a_chronological_holdout():
    frame = pd.read_csv(DATA_DIR / "production.csv")

    _, metrics = train_evaluate(frame)

    assert metrics["evaluation_type"] == "chronological holdout"
    assert metrics["train_rows"] > 0
    assert metrics["test_rows"] > 0
    assert metrics["train_end"] < metrics["test_start"]
    for metric in ("accuracy", "precision", "recall", "f1"):
        assert 0.0 <= metrics[metric] <= 1.0
    assert metrics["synthetic_data_only"] is True


def test_business_impact_exposes_arithmetic_and_expected_value():
    machine = {"machine_id": "M-1", "line_id": "LINE-A"}
    production = pd.DataFrame(
        [
            {
                "machine_id": "M-1",
                "line_id": "LINE-A",
                "timestamp": "2026-01-01T00:00:00Z",
                "target_output": 100,
                "actual_output": 90,
            },
            {
                "machine_id": "M-2",
                "line_id": "LINE-A",
                "timestamp": "2026-01-01T00:00:00Z",
                "target_output": 80,
                "actual_output": 70,
            },
        ]
    )
    orders = pd.DataFrame(
        [
            {
                "order_id": "ORD-1",
                "line_id": "LINE-A",
                "quantity": 100,
                "due_at": "2099-01-01T00:00:00Z",
                "unit_margin_usd": 10.0,
                "late_penalty_usd": 100.0,
            }
        ]
    )

    result = estimate_business_impact(
        machine,
        production,
        orders,
        {"quantity_on_hand": 100, "quantity_allocated": 10, "reorder_point": 50},
        risk_score=50,
        disruption_probability=0.2,
        estimated_downtime_hours=2,
    )

    assert result["lost_production_units"] == 50.0
    assert result["potential_financial_exposure"] == 500.0
    assert result["expected_financial_exposure"] == 100.0
    assert result["realized_losses"] == 0.0
    due_soon_orders = orders.copy()
    due_soon_orders["due_at"] = pd.Timestamp.now(tz="UTC") + pd.Timedelta(hours=1)
    due_soon = estimate_business_impact(
        machine,
        production,
        due_soon_orders,
        {"quantity_on_hand": 100, "quantity_allocated": 10, "reorder_point": 50},
        risk_score=50,
        disruption_probability=0.2,
        estimated_downtime_hours=2,
    )
    assert due_soon["potential_financial_exposure"] == 600.0
    assert due_soon["expected_financial_exposure"] == 120.0
    assert due_soon["affected_orders"][0]["late_penalty_exposure"] == 100.0
    assert due_soon["affected_orders"][0]["estimated_financial_impact"] == 600.0

    no_downtime = estimate_business_impact(
        machine,
        production,
        orders,
        {"quantity_on_hand": 100, "quantity_allocated": 10, "reorder_point": 50},
        risk_score=50,
        disruption_probability=0.2,
        estimated_downtime_hours=0,
    )
    assert no_downtime["affected_orders"] == []
    assert no_downtime["potential_financial_exposure"] == 0.0


def test_alert_lifecycle_requires_valid_transitions():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        alert = Alert(
            fingerprint="test-alert",
            alert_type="production_slowdown",
            severity="HIGH",
            description="Test alert",
            evidence_json="[]",
            recommended_action="Review",
            assigned_department="Plant Operations",
            assigned_role="plant_manager",
            status="OPEN",
            risk_score=75,
        )
        db.add(alert)
        db.commit()
        db.refresh(alert)

        updated = transition_alert(db, alert, "supervisor-1", "ACKNOWLEDGED")
        assert updated.status == "ACKNOWLEDGED"
        assert updated.acknowledged_by == "supervisor-1"
        with pytest.raises(ValueError, match="cannot transition"):
            transition_alert(db, alert, "supervisor-1", "OPEN")
    engine.dispose()


def test_legacy_alert_migration_backfills_and_normalizes():
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE alerts ("
                "id INTEGER PRIMARY KEY, fingerprint VARCHAR(160) NOT NULL, "
                "machine_id VARCHAR(40) NOT NULL, severity VARCHAR(20) NOT NULL, "
                "message TEXT NOT NULL, status VARCHAR(20) NOT NULL, "
                "risk_score INTEGER NOT NULL, created_at DATETIME NOT NULL, "
                "acknowledged_by VARCHAR(80), acknowledged_at DATETIME)"
            )
        )
        connection.execute(
            text(
                "INSERT INTO alerts "
                "(id, fingerprint, machine_id, severity, message, status, risk_score, created_at) "
                "VALUES (1, 'old', 'M-1', 'high', 'Legacy message', 'open', 70, "
                "'2026-01-01 00:00:00')"
            )
        )

    migrate_legacy_alert_table(engine)
    Base.metadata.create_all(engine)
    with engine.connect() as connection:
        row = connection.execute(
            text("SELECT description, status, severity, updated_at FROM alerts WHERE id = 1")
        ).one()

    assert row.description == "Legacy message"
    assert row.status == "OPEN"
    assert row.severity == "HIGH"
    assert row.updated_at is not None
    engine.dispose()
