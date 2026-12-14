"""Validated API request and response shapes."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Role = Literal[
    "ceo",
    "executive",
    "plant_manager",
    "maintenance_supervisor",
    "supervisor",
    "maintenance",
    "planner",
    "admin",
]


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=256)


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    username: str
    role: str


class UserResponse(BaseModel):
    id: int
    username: str
    role: str
    is_active: bool

    model_config = ConfigDict(from_attributes=True)


class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=80, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str = Field(min_length=12, max_length=256)
    role: Role


class UserUpdate(BaseModel):
    is_active: bool | None = None
    role: Role | None = None


class MaintenanceUpdate(BaseModel):
    work_order_status: Literal["scheduled", "in_progress", "completed"]
    maintenance_due: bool | None = None


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    data_ready: bool
    missing_files: list[str] = Field(default_factory=list)
    data_error: str | None = None
    database_ready: bool = True
    database_dialect: str
    machine_count: int = 0
    production_observation_count: int = 0


class DashboardSummary(BaseModel):
    machine_count: int
    healthy_machines: int
    machines_at_risk: int
    active_disruptions: int
    average_output_attainment_pct: float
    open_alerts: int
    critical_alerts: int
    estimated_financial_exposure: float
    orders_at_risk: int
    average_scrap_rate: float
    latest_data_at: str | None
    data_is_synthetic: bool = True


class RiskAssessment(BaseModel):
    machine_id: str
    line_id: str
    disruption_probability: float = Field(ge=0, le=1)
    risk_score: int = Field(ge=0, le=100)
    risk_level: Literal["low", "medium", "high"]
    risk_severity: str
    contributing_factors: list[dict]
    reasons: list[str]
    anomaly_score: float = Field(ge=0, le=100)
    is_anomaly: bool
    timestamp: str
    model_trained_at: str
    training_rows: int
    is_synthetic: bool = True


class AnomalyResult(BaseModel):
    machine_id: str
    line_id: str
    anomaly_score: float = Field(ge=0, le=100)
    is_anomaly: bool
    timestamp: str
    temperature_c: float
    vibration_mm_s: float
    scrap_rate: float
    evidence: list[str]


class ImpactRequest(BaseModel):
    machine_id: str = Field(min_length=1, max_length=40)
    estimated_downtime_hours: float | None = Field(default=None, ge=0, le=72)


class ImpactEstimate(BaseModel):
    machine_id: str
    line_id: str
    risk_score: int
    disruption_probability: float
    estimated_downtime_hours: float
    hourly_target_output: float
    hourly_actual_output: float
    lost_production_units: float
    potential_production_value_at_risk: float | None
    potential_financial_exposure: float | None
    expected_financial_exposure: float | None
    realized_losses: float
    estimated_recovery_hours: float
    alternative_capacity_units_per_hour: float
    available_material_quantity: float
    material_shortage_quantity: float
    inventory_shortage_at_reorder_point: bool
    affected_orders: list[dict]
    orders_at_delivery_risk: int
    currency: str
    assumptions: list[str]
    estimate_incomplete: bool


class RecommendationResult(BaseModel):
    id: int | None = None
    machine_id: str
    action: str
    problem_identified: str
    supporting_evidence: list[str]
    root_cause_hypothesis: str
    priority: Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]
    responsible_department: str
    expected_operational_benefit: str
    estimated_intervention_cost_usd: float | None
    approval_required: bool
    approval_status: str
    explanation: str
    status: str


class RecommendationDecision(BaseModel):
    approval_status: Literal["APPROVED", "REJECTED"]
    comment: str = Field(default="", max_length=500)


class AlertResponse(BaseModel):
    id: int
    machine_id: str | None
    line_id: str | None
    alert_type: str
    severity: str
    description: str
    evidence: list[str]
    recommended_action: str
    assigned_department: str
    assigned_role: str
    status: str
    risk_score: int
    created_at: str
    acknowledged_by: str | None
    resolved_by: str | None
    escalation_count: int


class SimulationRequest(BaseModel):
    machine_id: str = Field(min_length=1, max_length=40)
    disruption_type: Literal["current_risk", "machine_failure"] = "current_risk"


class SimulationResponse(BaseModel):
    machine_id: str
    disruption_type: str
    recommended_scenario: str
    scenarios: list[dict]
    decision_note: str


class ReportRequest(BaseModel):
    report_type: Literal[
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
