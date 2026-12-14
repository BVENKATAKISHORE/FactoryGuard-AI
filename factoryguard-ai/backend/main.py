"""FastAPI application wiring; operational and decision logic lives in services."""

import json
import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone

import pandas as pd
from fastapi import Depends, FastAPI, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.alert_engine import (
    create_alerts,
    escalate_alert,
    transition_alert,
)
from backend.auth import (
    authenticate_user,
    create_access_token,
    get_current_user,
    hash_password,
    initialize_demo_user,
    require_roles,
)
from backend.config import ALLOWED_ROLES, DATA_DIR
from backend.database import (
    Base,
    SessionLocal,
    engine,
    get_db,
    migrate_legacy_alert_table,
)
from backend.data_quality import DatasetValidationError
from backend.logging_setup import RequestLoggingMiddleware, configure_logging
from backend.model_training import train_and_save
from backend.models import (
    Alert,
    AuditLog,
    CustomerOrder,
    InventoryItem,
    Machine,
    MaintenanceRecord,
    ProductionRecord,
    Recommendation,
    SimulationResult,
    User,
)
from backend.schemas import (
    AlertResponse,
    AnomalyResult,
    DashboardSummary,
    HealthResponse,
    ImpactEstimate,
    ImpactRequest,
    LoginRequest,
    MaintenanceUpdate,
    RecommendationDecision,
    RecommendationResult,
    RiskAssessment,
    SimulationRequest,
    SimulationResponse,
    TokenResponse,
    UserCreate,
    UserResponse,
    UserUpdate,
)
from backend.services.analytics import (
    DataUnavailableError,
    get_anomaly_results,
    get_dashboard_summary,
    get_impact_result,
    get_impact_results,
    get_machine_status,
    get_predictions,
    get_recommendation_results,
    load_production,
    model_evaluation,
    persist_prediction_snapshots,
    report_data,
    save_recommendations,
)
from backend.services.audit import record_audit
from backend.services.seed_database import bootstrap_operational_data
from backend.simulation import simulate_scenarios

logger = logging.getLogger("factoryguard")
configure_logging()
startup_data_error: str | None = None


@asynccontextmanager
async def lifespan(_: FastAPI):
    global startup_data_error
    startup_data_error = None
    migrate_legacy_alert_table()
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        try:
            seed_summary = bootstrap_operational_data(db)
        except DatasetValidationError as exc:
            startup_data_error = str(exc)
            logger.error("Operational data bootstrap failed: %s", exc)
            seed_summary = {"seeded": 0}
        initialize_demo_user(db)
        logger.info("Database initialization complete: %s", seed_summary)
    yield


app = FastAPI(
    title="FactoryGuard AI",
    description=(
        "Manufacturing production disruption early warning and decision support. "
        "Synthetic estimates are clearly identified and are not industrial control."
    ),
    version="1.0.0",
    lifespan=lifespan,
)
app.add_middleware(RequestLoggingMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip()
        for origin in os.getenv(
            "CORS_ALLOWED_ORIGINS", "http://localhost:8501,http://127.0.0.1:8501"
        ).split(",")
        if origin.strip()
    ],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
)


@app.exception_handler(DataUnavailableError)
async def data_unavailable_handler(_, exc: DataUnavailableError):
    from fastapi.responses import JSONResponse

    return JSONResponse(status_code=503, content={"detail": str(exc)})


def _serialize_alert(alert: Alert) -> dict:
    return {
        "id": alert.id,
        "machine_id": alert.machine_id,
        "line_id": alert.line_id,
        "alert_type": alert.alert_type,
        "severity": alert.severity,
        "description": alert.description,
        "evidence": json.loads(alert.evidence_json or "[]"),
        "recommended_action": alert.recommended_action,
        "assigned_department": alert.assigned_department,
        "assigned_role": alert.assigned_role,
        "status": alert.status,
        "risk_score": alert.risk_score,
        "created_at": alert.created_at.isoformat(),
        "acknowledged_by": alert.acknowledged_by,
        "resolved_by": alert.resolved_by,
        "escalation_count": alert.escalation_count,
    }


def _machine_or_404(machine_id: str, db: Session) -> dict:
    machine = next(
        (
            row
            for row in get_machine_status(machine_id, db=db)
            if row["machine_id"] == machine_id
        ),
        None,
    )
    if machine is None:
        raise HTTPException(status_code=404, detail="Machine not found.")
    return machine


def _audit_commit(
    db: Session,
    user: User,
    action: str,
    target_type: str,
    target_id: str,
    details: dict | None = None,
) -> None:
    record_audit(
        db,
        actor=user.username,
        action=action,
        target_type=target_type,
        target_id=target_id,
        details=details,
    )
    db.commit()


def _can_manage_alert(user: User, alert: Alert) -> bool:
    if user.role in {"admin", "ceo", "executive", "plant_manager"}:
        return True
    return user.role == alert.assigned_role


@app.get("/health", response_model=HealthResponse, tags=["health"])
def health(db: Session = Depends(get_db)) -> HealthResponse:
    required = (
        "machines.csv",
        "production.csv",
        "maintenance.csv",
        "inventory.csv",
        "quality.csv",
        "orders.csv",
    )
    missing = [filename for filename in required if not (DATA_DIR / filename).is_file()]
    machine_count = db.query(Machine).count()
    observation_count = db.query(ProductionRecord).count()
    data_ready = not missing and machine_count > 0 and observation_count > 0
    data_error = startup_data_error
    if not data_ready and data_error is None:
        data_error = "Operational data is not loaded; check the CSV files and restart the API."
    return HealthResponse(
        status="ok" if data_ready else "degraded",
        data_ready=data_ready,
        missing_files=missing,
        data_error=data_error,
        database_ready=True,
        database_dialect=engine.dialect.name,
        machine_count=machine_count,
        production_observation_count=observation_count,
    )


@app.post("/auth/login", response_model=TokenResponse, tags=["authentication"])
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    user = authenticate_user(db, payload.username, payload.password)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
        )
    try:
        token = create_access_token(user.username, user.role)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return TokenResponse(access_token=token, username=user.username, role=user.role)


@app.get("/maintenance", tags=["factory monitoring"])
def maintenance_records(
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    records = (
        db.query(MaintenanceRecord)
        .order_by(MaintenanceRecord.maintenance_id)
        .all()
    )
    return [
        {
            "maintenance_id": row.maintenance_id,
            "machine_id": row.machine_id,
            "last_service_at": row.last_service_at.isoformat(),
            "days_since_maintenance": row.days_since_maintenance,
            "service_type": row.service_type,
            "maintenance_due": row.maintenance_due,
            "work_order_status": row.work_order_status,
        }
        for row in records
    ]


@app.patch("/maintenance/{maintenance_id}", tags=["factory monitoring"])
def update_maintenance_record(
    maintenance_id: str,
    payload: MaintenanceUpdate,
    actor: User = Depends(
        require_roles("maintenance_supervisor", "maintenance", "plant_manager")
    ),
    db: Session = Depends(get_db),
) -> dict:
    record = (
        db.query(MaintenanceRecord)
        .filter(MaintenanceRecord.maintenance_id == maintenance_id)
        .first()
    )
    if record is None:
        raise HTTPException(status_code=404, detail="Maintenance record not found.")
    record.work_order_status = payload.work_order_status
    if payload.work_order_status == "completed":
        record.maintenance_due = False
    elif payload.maintenance_due is not None:
        record.maintenance_due = payload.maintenance_due
    record_audit(
        db,
        actor.username,
        "maintenance_updated",
        "maintenance",
        maintenance_id,
        {
            "work_order_status": record.work_order_status,
            "maintenance_due": record.maintenance_due,
        },
    )
    db.commit()
    db.refresh(record)
    return {
        "maintenance_id": record.maintenance_id,
        "machine_id": record.machine_id,
        "maintenance_due": record.maintenance_due,
        "work_order_status": record.work_order_status,
    }


@app.get("/auth/me", response_model=UserResponse, tags=["authentication"])
def current_user(user: User = Depends(get_current_user)) -> UserResponse:
    return UserResponse.model_validate(user)


@app.get("/users", response_model=list[UserResponse], tags=["user administration"])
def list_users(
    _: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> list[UserResponse]:
    return [
        UserResponse.model_validate(user)
        for user in db.query(User).order_by(User.username).all()
    ]


@app.post("/users", response_model=UserResponse, status_code=201, tags=["user administration"])
def create_user(
    payload: UserCreate,
    actor: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> UserResponse:
    if payload.role not in ALLOWED_ROLES:
        raise HTTPException(status_code=422, detail="Unsupported user role.")
    user = User(
        username=payload.username,
        password_hash=hash_password(payload.password),
        role=payload.role,
    )
    db.add(user)
    try:
        db.flush()
        record_audit(db, actor.username, "user_created", "user", user.username, {"role": user.role})
        db.commit()
        db.refresh(user)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Username already exists.") from exc
    return UserResponse.model_validate(user)


@app.patch("/users/{user_id}", response_model=UserResponse, tags=["user administration"])
def update_user(
    user_id: int,
    payload: UserUpdate,
    actor: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> UserResponse:
    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise HTTPException(status_code=404, detail="User not found.")
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=422, detail="Provide at least one field to update.")
    for field, value in changes.items():
        setattr(user, field, value)
    record_audit(db, actor.username, "user_updated", "user", user.username, changes)
    db.commit()
    db.refresh(user)
    return UserResponse.model_validate(user)


@app.get("/dashboard", response_model=DashboardSummary, tags=["dashboard"])
@app.get("/dashboard/summary", response_model=DashboardSummary, tags=["dashboard"])
def dashboard_summary(
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DashboardSummary:
    return DashboardSummary(**get_dashboard_summary(db))


@app.get("/machines", tags=["factory monitoring"])
@app.get("/factory/machines", tags=["factory monitoring"])
def machines(
    line_id: str | None = None,
    risk_level: str | None = None,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    results = get_machine_status(db=db)
    if line_id:
        results = [item for item in results if item["line_id"] == line_id]
    if risk_level:
        results = [
            item for item in results if item["risk_level"] == risk_level.lower()
        ]
    return results


@app.get("/machines/{machine_id}", tags=["factory monitoring"])
def machine_detail(
    machine_id: str,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return _machine_or_404(machine_id, db)


@app.get("/production/trends", tags=["factory monitoring"])
def production_trends(
    line_id: str | None = None,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    frame = load_production(db)
    if line_id:
        frame = frame.loc[frame["line_id"].astype(str) == line_id]
    grouped = (
        frame.assign(timestamp=frame["timestamp"].dt.floor("D"))
        .groupby(["timestamp", "line_id"], as_index=False)
        .agg(
            actual_output=("actual_output", "sum"),
            target_output=("target_output", "sum"),
            downtime_minutes=("downtime_minutes", "sum"),
            average_scrap_rate=("scrap_rate", "mean"),
        )
        .sort_values("timestamp")
    )
    grouped["timestamp"] = grouped["timestamp"].astype(str)
    return grouped.to_dict(orient="records")


@app.post("/predict", response_model=list[RiskAssessment], tags=["AI analysis"])
def predict(
    actor: User = Depends(require_roles("ceo", "executive", "plant_manager", "supervisor", "maintenance_supervisor", "planner")),
    db: Session = Depends(get_db),
) -> list[dict]:
    results = get_predictions(db)
    persist_prediction_snapshots(db, results)
    _audit_commit(db, actor, "prediction_run", "risk_register", "latest", {"machines": len(results)})
    return results


@app.get("/predictions", response_model=list[RiskAssessment], tags=["AI analysis"])
@app.get("/risks", response_model=list[RiskAssessment], tags=["AI analysis"])
def risks(
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    return get_predictions(db)


@app.get("/anomalies", response_model=list[AnomalyResult], tags=["AI analysis"])
def anomalies(
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    return get_anomaly_results(db)


@app.get("/model/evaluation", tags=["AI analysis"])
def evaluation(_: User = Depends(get_current_user)) -> dict:
    return model_evaluation()


@app.post("/model/train", tags=["AI analysis"])
def train_model_endpoint(
    actor: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict:
    metrics = train_and_save(load_production(db))
    _audit_commit(db, actor, "model_trained", "model", "disruption_model", metrics)
    return metrics


@app.post("/impact", response_model=ImpactEstimate, tags=["business impact"])
def calculate_impact(
    payload: ImpactRequest,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    _machine_or_404(payload.machine_id, db)
    risk = next(
        (
            item
            for item in get_predictions(db)
            if item["machine_id"] == payload.machine_id
        ),
        None,
    )
    if risk is None:
        raise HTTPException(status_code=404, detail="Risk assessment not found.")
    return get_impact_result(
        payload.machine_id,
        risk,
        db,
        payload.estimated_downtime_hours,
    )


@app.get("/impact", response_model=list[ImpactEstimate], tags=["business impact"])
def impact_list(
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    return get_impact_results(db)


@app.post(
    "/recommendations",
    response_model=list[RecommendationResult],
    tags=["decision support"],
)
def create_recommendations(
    machine_id: str | None = None,
    actor: User = Depends(require_roles("ceo", "executive", "plant_manager", "planner")),
    db: Session = Depends(get_db),
) -> list[dict]:
    results = get_recommendation_results(machine_id, db)
    stored = save_recommendations(db, results, actor.username)
    for result, row in zip(results, stored):
        result["id"] = row.id
    _audit_commit(db, actor, "recommendations_generated", "recommendation", "batch", {"count": len(results)})
    return results


@app.get(
    "/recommendations",
    response_model=list[RecommendationResult],
    tags=["decision support"],
)
def recommendations(
    machine_id: str | None = None,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    query = db.query(Recommendation).order_by(Recommendation.created_at.desc())
    if machine_id:
        query = query.filter(Recommendation.machine_id == machine_id)
    stored = query.limit(500).all()
    if stored:
        return [
            {
                "id": row.id,
                "machine_id": row.machine_id,
                "action": row.action,
                "problem_identified": row.problem_identified,
                "supporting_evidence": json.loads(row.evidence_json or "[]"),
                "root_cause_hypothesis": row.root_cause_hypothesis,
                "priority": row.priority,
                "responsible_department": row.responsible_department,
                "expected_operational_benefit": row.expected_benefit,
                "estimated_intervention_cost_usd": row.estimated_cost_usd,
                "approval_required": row.approval_required,
                "approval_status": row.approval_status,
                "explanation": "Recommendation generated from synthetic operational inputs.",
                "status": row.status,
            }
            for row in stored
        ]
    return get_recommendation_results(machine_id, db)


@app.post("/recommendations/{recommendation_id}/decision", tags=["decision support"])
def decide_recommendation(
    recommendation_id: int,
    payload: RecommendationDecision,
    actor: User = Depends(require_roles("ceo", "executive", "plant_manager")),
    db: Session = Depends(get_db),
) -> dict:
    recommendation = (
        db.query(Recommendation)
        .filter(Recommendation.id == recommendation_id)
        .first()
    )
    if recommendation is None:
        raise HTTPException(status_code=404, detail="Recommendation not found.")
    recommendation.approval_status = payload.approval_status
    recommendation.status = payload.approval_status
    record_audit(
        db,
        actor.username,
        "recommendation_decided",
        "recommendation",
        str(recommendation_id),
        {"decision": payload.approval_status, "comment": payload.comment},
    )
    db.commit()
    return {
        "id": recommendation.id,
        "approval_status": recommendation.approval_status,
        "status": recommendation.status,
    }


@app.post("/alerts/evaluate", response_model=list[AlertResponse], tags=["alerts"])
def evaluate_alerts(
    actor: User = Depends(require_roles("ceo", "executive", "plant_manager", "supervisor", "maintenance_supervisor", "planner")),
    db: Session = Depends(get_db),
) -> list[dict]:
    created = create_alerts(
        db,
        get_predictions(db),
        get_machine_status(db=db),
        get_anomaly_results(db),
    )
    _audit_commit(db, actor, "alerts_evaluated", "alert", "batch", {"created": len(created)})
    return [_serialize_alert(alert) for alert in created]


@app.get("/alerts", response_model=list[AlertResponse], tags=["alerts"])
def alerts(
    alert_status: str | None = Query(default=None, alias="status"),
    severity: str | None = None,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    query = db.query(Alert).order_by(Alert.created_at.desc())
    if alert_status:
        query = query.filter(Alert.status == alert_status.upper())
    if severity:
        query = query.filter(Alert.severity == severity.upper())
    return [_serialize_alert(row) for row in query.limit(500).all()]


@app.post(
    "/alerts/{alert_id}/acknowledge",
    response_model=AlertResponse,
    tags=["alerts"],
)
def acknowledge_alert(
    alert_id: int,
    actor: User = Depends(require_roles("ceo", "executive", "plant_manager", "supervisor", "maintenance_supervisor", "maintenance", "planner")),
    db: Session = Depends(get_db),
) -> dict:
    return _transition_alert_endpoint(alert_id, "ACKNOWLEDGED", actor, db)


@app.post("/alerts/{alert_id}/in-progress", response_model=AlertResponse, tags=["alerts"])
def set_alert_in_progress(
    alert_id: int,
    actor: User = Depends(require_roles("ceo", "executive", "plant_manager", "supervisor", "maintenance_supervisor", "maintenance")),
    db: Session = Depends(get_db),
) -> dict:
    return _transition_alert_endpoint(alert_id, "IN_PROGRESS", actor, db)


@app.post(
    "/alerts/{alert_id}/resolve",
    response_model=AlertResponse,
    tags=["alerts"],
)
def resolve_alert(
    alert_id: int,
    actor: User = Depends(require_roles("ceo", "executive", "plant_manager", "supervisor", "maintenance_supervisor", "maintenance")),
    db: Session = Depends(get_db),
) -> dict:
    return _transition_alert_endpoint(alert_id, "RESOLVED", actor, db)


@app.post("/alerts/{alert_id}/escalate", response_model=AlertResponse, tags=["alerts"])
def escalate(
    alert_id: int,
    actor: User = Depends(require_roles("ceo", "executive", "plant_manager")),
    db: Session = Depends(get_db),
) -> dict:
    alert = db.query(Alert).filter(Alert.id == alert_id).first()
    if alert is None:
        raise HTTPException(status_code=404, detail="Alert not found.")
    try:
        updated = escalate_alert(db, alert)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    record_audit(db, actor.username, "alert_escalated", "alert", str(alert_id), {"assigned_role": updated.assigned_role})
    db.commit()
    return _serialize_alert(updated)


def _transition_alert_endpoint(
    alert_id: int,
    new_status: str,
    actor: User,
    db: Session,
) -> dict:
    alert = db.query(Alert).filter(Alert.id == alert_id).first()
    if alert is None:
        raise HTTPException(status_code=404, detail="Alert not found.")
    if not _can_manage_alert(actor, alert):
        raise HTTPException(status_code=403, detail="Alert is assigned to another role.")
    try:
        updated = transition_alert(db, alert, actor.username, new_status)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    record_audit(db, actor.username, f"alert_{new_status.lower()}", "alert", str(alert_id))
    db.commit()
    return _serialize_alert(updated)


@app.post("/simulate", response_model=SimulationResponse, tags=["simulation"])
@app.post("/simulations", response_model=SimulationResponse, tags=["simulation"])
def simulate(
    request: SimulationRequest,
    actor: User = Depends(require_roles("ceo", "executive", "plant_manager", "planner")),
    db: Session = Depends(get_db),
) -> dict:
    machine = _machine_or_404(request.machine_id, db)
    risk = next(
        item
        for item in get_predictions(db)
        if item["machine_id"] == request.machine_id
    )
    material = (
        db.query(InventoryItem)
        .filter(InventoryItem.material_id == str(machine["material_id"]))
        .first()
    )
    line_orders = (
        db.query(CustomerOrder)
        .filter(CustomerOrder.line_id == str(machine["line_id"]))
        .all()
    )
    result = simulate_scenarios(
        machine=machine,
        production=load_production(db),
        orders=pd.DataFrame(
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
                for row in line_orders
            ]
        ),
        inventory={
            "quantity_on_hand": material.quantity_on_hand,
            "quantity_allocated": material.quantity_allocated,
            "reorder_point": material.reorder_point,
        }
        if material is not None
        else {},
        assessment=risk,
        disruption_type=request.disruption_type,
    )
    db.add(
        SimulationResult(
            scenario_name=result["recommended_scenario"],
            machine_id=request.machine_id,
            action=request.disruption_type,
            baseline_json=json.dumps(result["scenarios"][0], sort_keys=True),
            outcome_json=json.dumps(result, sort_keys=True),
            assumptions_json=json.dumps(result["decision_note"]),
            created_by=actor.username,
        )
    )
    record_audit(
        db,
        actor.username,
        "simulation_created",
        "simulation",
        request.machine_id,
        {"disruption_type": request.disruption_type},
    )
    db.commit()
    return result


@app.get("/reports/types", tags=["reports"])
def report_types(_: User = Depends(get_current_user)) -> list[str]:
    return [
        "machines",
        "production",
        "risks",
        "maintenance",
        "inventory",
        "quality",
        "impact",
        "orders",
        "alerts",
        "recommendations",
        "simulations",
        "audit",
    ]


@app.get("/reports", tags=["reports"])
def reports(
    report_type: str = Query(default="risks"),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    try:
        frame = report_data(report_type, db)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    frame.insert(0, "report_generated_at_utc", datetime.now(timezone.utc).isoformat())
    frame.insert(1, "data_source", "synthetic demonstration data")
    content = frame.to_csv(index=False, lineterminator="\n")
    return Response(
        content=content,
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="factoryguard-{report_type}.csv"'
        },
    )


@app.get("/reports/model-evaluation", tags=["reports"])
def evaluation_report(_: User = Depends(get_current_user)) -> dict:
    return model_evaluation()


@app.get("/audit", tags=["audit"])
def audit_events(
    limit: int = Query(default=100, ge=1, le=500),
    _: User = Depends(require_roles("ceo", "executive", "plant_manager", "admin")),
    db: Session = Depends(get_db),
) -> list[dict]:
    records = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit).all()
    return [
        {
            "id": row.id,
            "actor": row.actor_username,
            "action": row.action,
            "target_type": row.target_type,
            "target_id": row.target_id,
            "details": json.loads(row.details_json or "{}"),
            "created_at": row.created_at.isoformat(),
        }
        for row in records
    ]
