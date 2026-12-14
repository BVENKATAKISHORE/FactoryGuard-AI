from fastapi.testclient import TestClient

from backend.auth import get_current_user
from backend.database import engine
from backend.main import app
from backend.models import User


def test_health_reports_generated_data():
    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["data_ready"] is True
    assert response.json()["database_dialect"] == engine.dialect.name


def test_predictions_require_authentication():
    with TestClient(app) as client:
        response = client.get("/predictions")

    assert response.status_code == 401


def test_simulation_rejects_maintenance_role():
    app.dependency_overrides[get_current_user] = lambda: User(
        username="maint",
        password_hash="unused",
        role="maintenance",
        is_active=True,
    )
    try:
        with TestClient(app) as client:
            response = client.post(
                "/simulations",
                json={
                    "machine_id": "M-100",
                    "disruption_type": "machine_failure",
                },
            )
    finally:
        app.dependency_overrides.pop(get_current_user, None)

    assert response.status_code == 403
