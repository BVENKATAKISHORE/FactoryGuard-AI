"""SQLAlchemy persistence models for factory operations and decisions."""

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from backend.database import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(256))
    role: Mapped[str] = mapped_column(String(40), index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class ProductionLine(Base):
    __tablename__ = "production_lines"

    line_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    plant_name: Mapped[str] = mapped_column(String(100), default="Demo Manufacturing Plant")
    name: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class InventoryItem(Base):
    __tablename__ = "inventory"

    material_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    description: Mapped[str] = mapped_column(String(200))
    quantity_on_hand: Mapped[float] = mapped_column(Float)
    quantity_allocated: Mapped[float] = mapped_column(Float)
    reorder_point: Mapped[float] = mapped_column(Float)
    supplier_lead_time_days: Mapped[int] = mapped_column(Integer)
    unit_cost_usd: Mapped[float] = mapped_column(Float)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class Machine(Base):
    __tablename__ = "machines"

    machine_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    line_id: Mapped[str] = mapped_column(ForeignKey("production_lines.line_id"), index=True)
    machine_type: Mapped[str] = mapped_column(String(80))
    material_id: Mapped[str] = mapped_column(ForeignKey("inventory.material_id"), index=True)
    criticality: Mapped[str] = mapped_column(String(20), default="standard")
    rated_speed_rpm: Mapped[float] = mapped_column(Float)
    planned_output_per_hour: Mapped[float] = mapped_column(Float)
    state: Mapped[str] = mapped_column(String(30), default="running")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class ProductionRecord(Base):
    __tablename__ = "production_records"
    __table_args__ = (
        UniqueConstraint("machine_id", "observed_at", name="uq_production_machine_time"),
        Index("ix_production_machine_time", "machine_id", "observed_at"),
        Index("ix_production_line_time", "line_id", "observed_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    machine_id: Mapped[str] = mapped_column(ForeignKey("machines.machine_id"))
    line_id: Mapped[str] = mapped_column(ForeignKey("production_lines.line_id"))
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    target_output: Mapped[int] = mapped_column(Integer)
    actual_output: Mapped[int] = mapped_column(Integer)
    downtime_minutes: Mapped[float] = mapped_column(Float)
    cycle_time_minutes: Mapped[float] = mapped_column(Float)
    scrap_rate: Mapped[float] = mapped_column(Float)
    vibration_mm_s: Mapped[float] = mapped_column(Float)
    temperature_c: Mapped[float] = mapped_column(Float)
    machine_speed_rpm: Mapped[float] = mapped_column(Float)
    operating_hours: Mapped[float] = mapped_column(Float)
    material_shortage: Mapped[bool] = mapped_column(Boolean)
    staffing_gap: Mapped[int] = mapped_column(Integer)
    days_since_maintenance: Mapped[float] = mapped_column(Float)
    disruption_next_shift: Mapped[bool] = mapped_column(Boolean)


class MaintenanceRecord(Base):
    __tablename__ = "maintenance_records"

    maintenance_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    machine_id: Mapped[str] = mapped_column(ForeignKey("machines.machine_id"), index=True)
    last_service_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    days_since_maintenance: Mapped[int] = mapped_column(Integer)
    service_type: Mapped[str] = mapped_column(String(40))
    maintenance_due: Mapped[bool] = mapped_column(Boolean)
    work_order_status: Mapped[str] = mapped_column(String(40))


class QualityInspection(Base):
    __tablename__ = "quality_inspections"

    inspection_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    machine_id: Mapped[str] = mapped_column(ForeignKey("machines.machine_id"), index=True)
    line_id: Mapped[str] = mapped_column(ForeignKey("production_lines.line_id"), index=True)
    inspected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    inspected_units: Mapped[int] = mapped_column(Integer)
    defect_count: Mapped[int] = mapped_column(Integer)
    scrap_rate: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(30))


class CustomerOrder(Base):
    __tablename__ = "customer_orders"

    order_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    line_id: Mapped[str] = mapped_column(ForeignKey("production_lines.line_id"), index=True)
    product_id: Mapped[str] = mapped_column(String(80))
    quantity: Mapped[int] = mapped_column(Integer)
    priority: Mapped[str] = mapped_column(String(30), index=True)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    unit_margin_usd: Mapped[float] = mapped_column(Float)
    late_penalty_usd: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(30))


class PredictionSnapshot(Base):
    __tablename__ = "prediction_snapshots"

    id: Mapped[int] = mapped_column(primary_key=True)
    machine_id: Mapped[str] = mapped_column(ForeignKey("machines.machine_id"), index=True)
    predicted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    disruption_probability: Mapped[float] = mapped_column(Float)
    risk_score: Mapped[int] = mapped_column(Integer)
    risk_level: Mapped[str] = mapped_column(String(20))
    model_version: Mapped[str] = mapped_column(String(80))
    evidence_json: Mapped[str] = mapped_column(Text)
    synthetic_data_only: Mapped[bool] = mapped_column(Boolean, default=True)


class RiskAssessment(Base):
    __tablename__ = "risk_assessments"

    id: Mapped[int] = mapped_column(primary_key=True)
    machine_id: Mapped[str] = mapped_column(ForeignKey("machines.machine_id"), index=True)
    assessed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    overall_score: Mapped[int] = mapped_column(Integer)
    category: Mapped[str] = mapped_column(String(20))
    factors_json: Mapped[str] = mapped_column(Text)


class Alert(Base):
    __tablename__ = "alerts"
    __table_args__ = (
        UniqueConstraint("fingerprint", name="uq_alert_fingerprint"),
        Index("ix_alert_status_severity", "status", "severity"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(160), unique=True, index=True)
    machine_id: Mapped[str | None] = mapped_column(
        ForeignKey("machines.machine_id"), nullable=True, index=True
    )
    line_id: Mapped[str | None] = mapped_column(
        ForeignKey("production_lines.line_id"), nullable=True, index=True
    )
    alert_type: Mapped[str] = mapped_column(String(40), default="disruption_risk")
    severity: Mapped[str] = mapped_column(String(20), index=True)
    description: Mapped[str] = mapped_column(Text)
    evidence_json: Mapped[str] = mapped_column(Text, default="[]")
    recommended_action: Mapped[str] = mapped_column(Text, default="")
    assigned_department: Mapped[str] = mapped_column(String(80), default="Plant Operations")
    assigned_role: Mapped[str] = mapped_column(String(40), default="plant_manager")
    status: Mapped[str] = mapped_column(String(20), default="OPEN", index=True)
    risk_score: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    acknowledged_by: Mapped[str | None] = mapped_column(String(80), nullable=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_by: Mapped[str | None] = mapped_column(String(80), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    escalation_count: Mapped[int] = mapped_column(Integer, default=0)
    last_escalated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Recommendation(Base):
    __tablename__ = "recommendations"

    id: Mapped[int] = mapped_column(primary_key=True)
    machine_id: Mapped[str] = mapped_column(ForeignKey("machines.machine_id"), index=True)
    action: Mapped[str] = mapped_column(String(80))
    problem_identified: Mapped[str] = mapped_column(Text)
    evidence_json: Mapped[str] = mapped_column(Text)
    root_cause_hypothesis: Mapped[str] = mapped_column(Text)
    priority: Mapped[str] = mapped_column(String(20), index=True)
    responsible_department: Mapped[str] = mapped_column(String(80))
    expected_benefit: Mapped[str] = mapped_column(Text)
    estimated_cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    approval_required: Mapped[bool] = mapped_column(Boolean, default=True)
    approval_status: Mapped[str] = mapped_column(String(30), default="PENDING")
    status: Mapped[str] = mapped_column(String(30), default="PROPOSED")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    created_by: Mapped[str | None] = mapped_column(String(80), nullable=True)


class SimulationResult(Base):
    __tablename__ = "simulation_results"

    id: Mapped[int] = mapped_column(primary_key=True)
    scenario_name: Mapped[str] = mapped_column(String(100))
    machine_id: Mapped[str] = mapped_column(ForeignKey("machines.machine_id"), index=True)
    action: Mapped[str] = mapped_column(String(80))
    baseline_json: Mapped[str] = mapped_column(Text)
    outcome_json: Mapped[str] = mapped_column(Text)
    assumptions_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    created_by: Mapped[str] = mapped_column(String(80))


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    actor_username: Mapped[str] = mapped_column(String(80), index=True)
    action: Mapped[str] = mapped_column(String(80), index=True)
    target_type: Mapped[str] = mapped_column(String(80))
    target_id: Mapped[str] = mapped_column(String(100))
    details_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)
