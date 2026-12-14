"""Generate reproducible, cross-referenced synthetic manufacturing data."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"


def generate(seed: int = 42) -> dict[str, int]:
    rng = np.random.default_rng(seed)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    now = pd.Timestamp.now(tz="UTC").floor("h")
    machine_specs = [
        (f"M-{100 + index}", f"LINE-{chr(65 + index // 4)}",
         ("CNC", "Press", "Welder", "Assembler")[index % 4],
         f"MAT-{1 + index // 3:02d}")
        for index in range(12)
    ]
    history = pd.date_range(end=now, periods=120, freq="4h")
    initial_service_days = {
        machine_id: int(rng.integers(5, 58))
        for machine_id, _, _, _ in machine_specs
    }

    inventory_rows = []
    inventory_by_material = {}
    for index in range(1, 5):
        material_id = f"MAT-{index:02d}"
        reorder_point = int(rng.integers(80, 160))
        quantity = int(rng.integers(30, 420))
        inventory_by_material[material_id] = quantity < reorder_point
        inventory_rows.append(
            {
                "material_id": material_id,
                "description": f"Synthetic production material {index}",
                "quantity_on_hand": quantity,
                "quantity_allocated": int(rng.integers(0, min(quantity, 60) + 1)),
                "reorder_point": reorder_point,
                "supplier_lead_time_days": int(rng.integers(2, 15)),
                "unit_cost_usd": round(float(rng.uniform(3.0, 40.0)), 2),
            }
        )

    production_rows = []
    quality_rows = []
    maintenance_rows = []
    machine_metadata = {}
    for machine_index, (machine_id, line_id, machine_type, material_id) in enumerate(machine_specs):
        base_cycle = float(rng.uniform(2.0, 8.0))
        rated_speed = float(rng.uniform(700.0, 1800.0))
        starting_service_days = initial_service_days[machine_id]
        machine_metadata[machine_id] = {
            "line_id": line_id,
            "machine_type": machine_type,
            "material_id": material_id,
            "criticality": "high" if machine_index in (0, 4, 8) else "standard",
            "rated_speed_rpm": round(rated_speed, 1),
            "planned_output_per_hour": round(60.0 / base_cycle, 1),
        }
        for point_index, timestamp in enumerate(history):
            degradation = point_index / max(1, len(history) - 1)
            vibration = max(0.1, rng.normal(1.0 + degradation * 1.2, 0.3))
            temperature = rng.normal(66.0 + degradation * 8.0, 4.0)
            material_shortage = int(
                inventory_by_material[material_id] or rng.random() < 0.015
            )
            staffing_gap = int(rng.choice([0, 1, 2], p=[0.74, 0.18, 0.08]))
            downtime = int(max(0, rng.normal(5 + degradation * 13, 9)))
            if vibration > 2.5 and rng.random() < 0.35:
                downtime += int(rng.integers(15, 55))
            scrap_rate = float(
                np.clip(
                    rng.normal(0.018 + degradation * 0.025 + vibration * 0.004, 0.012),
                    0.0,
                    0.18,
                )
            )
            cycle_time = max(
                0.5,
                rng.normal(base_cycle * (1.0 + degradation * 0.08), base_cycle * 0.08),
            )

            # A planted gradual equipment degradation creates a visible demo case.
            if machine_id == "M-103" and point_index >= len(history) - 5:
                severity = (point_index - (len(history) - 6)) / 5.0
                vibration = max(vibration, 2.4 + severity * 0.25)
                temperature = max(temperature, 82.0 + severity * 3.0)
                downtime += int(15 + severity * 25)
                material_shortage = int(severity > 0.7)
                staffing_gap = max(staffing_gap, int(severity > 0.6))
                scrap_rate = max(scrap_rate, 0.045 + severity * 0.04)
                cycle_time = max(cycle_time, base_cycle * (1.15 + severity * 0.25))

            machine_speed = max(
                0.0,
                rated_speed * (1.0 - min(0.45, downtime / 180.0 + vibration / 30.0))
                * float(rng.uniform(0.94, 1.02)),
            )
            target_output = int(max(1, round(240.0 / base_cycle)))
            loss_factor = min(
                0.9,
                downtime / 120.0
                + material_shortage * 0.20
                + staffing_gap * 0.07
                + scrap_rate * 0.65,
            )
            actual_output = max(
                0,
                int(round(target_output * (1.0 - loss_factor) * rng.uniform(0.88, 1.05))),
            )
            days_since_service = starting_service_days + (point_index * 4.0 / 24.0)
            production_rows.append(
                {
                    "timestamp": timestamp.isoformat(),
                    "machine_id": machine_id,
                    "line_id": line_id,
                    "machine_type": machine_type,
                    "target_output": target_output,
                    "actual_output": actual_output,
                    "downtime_minutes": downtime,
                    "cycle_time_minutes": round(cycle_time, 3),
                    "scrap_rate": round(scrap_rate, 4),
                    "vibration_mm_s": round(float(vibration), 3),
                    "temperature_c": round(float(temperature), 2),
                    "machine_speed_rpm": round(float(machine_speed), 1),
                    "operating_hours": round(point_index * 4.0, 1),
                    "material_shortage": material_shortage,
                    "staffing_gap": staffing_gap,
                    "days_since_maintenance": round(days_since_service, 1),
                }
            )
            inspected = int(rng.integers(40, 160))
            defect_count = min(inspected, int(round(inspected * scrap_rate)))
            quality_rows.append(
                {
                    "inspection_id": f"QI-{machine_id}-{point_index:03d}",
                    "timestamp": timestamp.isoformat(),
                    "machine_id": machine_id,
                    "line_id": line_id,
                    "inspected_units": inspected,
                    "defect_count": defect_count,
                    "scrap_rate": round(defect_count / inspected, 4),
                    "status": "deviation" if defect_count / inspected >= 0.06 else "within_limit",
                }
            )

        service_date = now - pd.Timedelta(days=starting_service_days)
        maintenance_rows.append(
            {
                "maintenance_id": f"WO-{machine_id}",
                "machine_id": machine_id,
                "last_service_at": service_date.isoformat(),
                "days_since_maintenance": starting_service_days,
                "service_type": "preventive",
                "maintenance_due": starting_service_days >= 45,
                "work_order_status": "open" if starting_service_days >= 52 else "scheduled",
            }
        )

    production = pd.DataFrame(production_rows).sort_values(
        ["timestamp", "machine_id"]
    ).reset_index(drop=True)
    future = production.groupby("machine_id", sort=False)
    next_reading = future[
        [
            "temperature_c",
            "vibration_mm_s",
            "downtime_minutes",
            "scrap_rate",
            "material_shortage",
            "staffing_gap",
            "days_since_maintenance",
        ]
    ].shift(-1)
    event_probability = (
        0.015
        + 0.16 * (next_reading["temperature_c"] >= 82)
        + 0.20 * (next_reading["vibration_mm_s"] >= 2.55)
        + 0.16 * (next_reading["downtime_minutes"] >= 35)
        + 0.14 * (next_reading["scrap_rate"] >= 0.055)
        + 0.15 * (next_reading["material_shortage"] > 0)
        + 0.08 * (next_reading["staffing_gap"] >= 2)
        + 0.06 * (next_reading["days_since_maintenance"] >= 55)
    ).fillna(0.0).clip(0.0, 0.9)
    production["disruption_next_shift"] = (
        rng.random(len(production)) < event_probability.to_numpy()
    ).astype(int)

    latest_by_machine = (
        production.sort_values("timestamp")
        .groupby("machine_id", sort=False)
        .tail(1)
        .set_index("machine_id")
    )
    machines_rows = []
    for machine_id, metadata in machine_metadata.items():
        latest = latest_by_machine.loc[machine_id]
        state = "attention" if (
            latest["downtime_minutes"] >= 40
            or latest["material_shortage"]
            or latest["scrap_rate"] >= 0.07
            or latest["temperature_c"] >= 85
            or latest["vibration_mm_s"] >= 2.8
        ) else "running"
        machines_rows.append(
            {
                "machine_id": machine_id,
                "line_id": metadata["line_id"],
                "machine_type": metadata["machine_type"],
                "material_id": metadata["material_id"],
                "criticality": metadata["criticality"],
                "rated_speed_rpm": metadata["rated_speed_rpm"],
                "state": state,
                "planned_output_per_hour": metadata["planned_output_per_hour"],
            }
        )

    order_rows = []
    for order_index in range(1, 61):
        line_id = f"LINE-{chr(65 + ((order_index - 1) % 3))}"
        order_rows.append(
            {
                "order_id": f"ORD-{order_index:04d}",
                "line_id": line_id,
                "product_id": f"PROD-{1 + (order_index % 6):02d}",
                "quantity": int(rng.integers(80, 700)),
                "priority": str(
                    rng.choice(["standard", "high", "urgent"], p=[0.55, 0.30, 0.15])
                ),
                "due_at": (
                    now + pd.Timedelta(hours=int(rng.integers(4, 121)))
                ).isoformat(),
                "unit_margin_usd": round(float(rng.uniform(5.0, 80.0)), 2),
                "late_penalty_usd": round(float(rng.uniform(50.0, 600.0)), 2),
                "status": "in_progress" if order_index % 3 else "planned",
            }
        )

    datasets = {
        "machines.csv": pd.DataFrame(machines_rows),
        "production.csv": production,
        "maintenance.csv": pd.DataFrame(maintenance_rows),
        "inventory.csv": pd.DataFrame(inventory_rows),
        "quality.csv": pd.DataFrame(quality_rows),
        "orders.csv": pd.DataFrame(order_rows),
    }
    counts = {}
    for filename, frame in datasets.items():
        frame.to_csv(DATA_DIR / filename, index=False)
        counts[filename] = len(frame)
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    arguments = parser.parse_args()
    for filename, row_count in generate(seed=arguments.seed).items():
        print(f"Generated {filename}: {row_count} rows")
    print(f"Data directory: {DATA_DIR}")
