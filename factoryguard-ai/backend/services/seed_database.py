"""Initialize operational tables from validated CSV demonstration data."""

from datetime import datetime

import pandas as pd
from sqlalchemy.orm import Session

from backend.config import DATA_DIR
from backend.data_quality import preprocess_production, validate_datasets
from backend.models import (
    CustomerOrder,
    InventoryItem,
    Machine,
    MaintenanceRecord,
    ProductionLine,
    ProductionRecord,
    QualityInspection,
)


def _as_datetime(value: object) -> datetime:
    return pd.to_datetime(value, utc=True).to_pydatetime()


def bootstrap_operational_data(db: Session) -> dict[str, int]:
    """Load all related synthetic datasets once; validate before committing any rows."""
    if db.query(Machine).first() is not None:
        return {"seeded": 0}
    validate_datasets(DATA_DIR)
    machines = pd.read_csv(DATA_DIR / "machines.csv")
    production, _ = preprocess_production(pd.read_csv(DATA_DIR / "production.csv"))
    maintenance = pd.read_csv(DATA_DIR / "maintenance.csv")
    inventory = pd.read_csv(DATA_DIR / "inventory.csv")
    quality = pd.read_csv(DATA_DIR / "quality.csv")
    orders = pd.read_csv(DATA_DIR / "orders.csv")

    try:
        lines = sorted(set(machines["line_id"].astype(str)))
        db.add_all(
            [
                ProductionLine(
                    line_id=line,
                    name=f"Production {line}",
                )
                for line in lines
            ]
        )
        db.add_all(
            [
                InventoryItem(
                    material_id=str(row.material_id),
                    description=str(row.description),
                    quantity_on_hand=float(row.quantity_on_hand),
                    quantity_allocated=float(row.quantity_allocated),
                    reorder_point=float(row.reorder_point),
                    supplier_lead_time_days=int(row.supplier_lead_time_days),
                    unit_cost_usd=float(row.unit_cost_usd),
                )
                for row in inventory.itertuples(index=False)
            ]
        )
        db.flush()
        db.add_all(
            [
                Machine(
                    machine_id=str(row.machine_id),
                    line_id=str(row.line_id),
                    machine_type=str(row.machine_type),
                    material_id=str(row.material_id),
                    criticality=str(row.criticality),
                    rated_speed_rpm=float(row.rated_speed_rpm),
                    planned_output_per_hour=float(row.planned_output_per_hour),
                    state=str(row.state),
                )
                for row in machines.itertuples(index=False)
            ]
        )
        db.flush()
        db.add_all(
            [
                ProductionRecord(
                    machine_id=str(row.machine_id),
                    line_id=str(row.line_id),
                    observed_at=_as_datetime(row.timestamp),
                    target_output=int(row.target_output),
                    actual_output=int(row.actual_output),
                    downtime_minutes=float(row.downtime_minutes),
                    cycle_time_minutes=float(row.cycle_time_minutes),
                    scrap_rate=float(row.scrap_rate),
                    vibration_mm_s=float(row.vibration_mm_s),
                    temperature_c=float(row.temperature_c),
                    machine_speed_rpm=float(row.machine_speed_rpm),
                    operating_hours=float(row.operating_hours),
                    material_shortage=bool(row.material_shortage),
                    staffing_gap=int(row.staffing_gap),
                    days_since_maintenance=float(row.days_since_maintenance),
                    disruption_next_shift=bool(row.disruption_next_shift),
                )
                for row in production.itertuples(index=False)
            ]
        )
        db.add_all(
            [
                MaintenanceRecord(
                    maintenance_id=str(row.maintenance_id),
                    machine_id=str(row.machine_id),
                    last_service_at=_as_datetime(row.last_service_at),
                    days_since_maintenance=int(row.days_since_maintenance),
                    service_type=str(row.service_type),
                    maintenance_due=bool(row.maintenance_due),
                    work_order_status=str(row.work_order_status),
                )
                for row in maintenance.itertuples(index=False)
            ]
        )
        db.add_all(
            [
                QualityInspection(
                    inspection_id=str(row.inspection_id),
                    machine_id=str(row.machine_id),
                    line_id=str(row.line_id),
                    inspected_at=_as_datetime(row.timestamp),
                    inspected_units=int(row.inspected_units),
                    defect_count=int(row.defect_count),
                    scrap_rate=float(row.scrap_rate),
                    status=str(row.status),
                )
                for row in quality.itertuples(index=False)
            ]
        )
        db.add_all(
            [
                CustomerOrder(
                    order_id=str(row.order_id),
                    line_id=str(row.line_id),
                    product_id=str(row.product_id),
                    quantity=int(row.quantity),
                    priority=str(row.priority),
                    due_at=_as_datetime(row.due_at),
                    unit_margin_usd=float(row.unit_margin_usd),
                    late_penalty_usd=float(row.late_penalty_usd),
                    status=str(row.status),
                )
                for row in orders.itertuples(index=False)
            ]
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    return {
        "machines": len(machines),
        "production_records": len(production),
        "maintenance_records": len(maintenance),
        "inventory_items": len(inventory),
        "quality_inspections": len(quality),
        "customer_orders": len(orders),
    }
