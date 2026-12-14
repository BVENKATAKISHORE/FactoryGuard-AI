"""Dataset preprocessing, schema checks, and cross-file consistency validation."""

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

DATASET_COLUMNS = {
    "machines.csv": {
        "machine_id",
        "line_id",
        "machine_type",
        "material_id",
        "criticality",
        "rated_speed_rpm",
        "planned_output_per_hour",
        "state",
    },
    "production.csv": {
        "timestamp",
        "machine_id",
        "line_id",
        "target_output",
        "actual_output",
        "downtime_minutes",
        "temperature_c",
        "vibration_mm_s",
        "machine_speed_rpm",
        "operating_hours",
        "scrap_rate",
        "disruption_next_shift",
        "cycle_time_minutes",
        "material_shortage",
        "staffing_gap",
        "days_since_maintenance",
    },
    "maintenance.csv": {
        "maintenance_id",
        "machine_id",
        "last_service_at",
        "days_since_maintenance",
        "service_type",
        "maintenance_due",
        "work_order_status",
    },
    "inventory.csv": {
        "material_id",
        "description",
        "quantity_on_hand",
        "quantity_allocated",
        "reorder_point",
        "supplier_lead_time_days",
        "unit_cost_usd",
    },
    "quality.csv": {
        "inspection_id",
        "timestamp",
        "machine_id",
        "line_id",
        "inspected_units",
        "defect_count",
        "scrap_rate",
        "status",
    },
    "orders.csv": {
        "order_id",
        "line_id",
        "quantity",
        "due_at",
        "priority",
        "product_id",
        "status",
        "unit_margin_usd",
        "late_penalty_usd",
    },
}


class DatasetValidationError(ValueError):
    """Raised when a dataset cannot safely support analysis."""


def preprocess_production(frame: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int]]:
    required = DATASET_COLUMNS["production.csv"]
    missing = required.difference(frame.columns)
    if missing:
        raise DatasetValidationError(
            f"Production data is missing columns: {', '.join(sorted(missing))}"
        )
    result = frame.copy()
    before = len(result)
    result["timestamp"] = pd.to_datetime(
        result["timestamp"], utc=True, errors="coerce"
    )
    invalid_timestamps = int(result["timestamp"].isna().sum())
    if invalid_timestamps:
        raise DatasetValidationError(
            f"Production data contains {invalid_timestamps} invalid timestamps."
        )

    exact_duplicates = int(result.duplicated().sum())
    if exact_duplicates:
        result = result.drop_duplicates().copy()
    key_duplicates = int(result.duplicated(["machine_id", "timestamp"]).sum())
    if key_duplicates:
        raise DatasetValidationError(
            f"Production data contains {key_duplicates} duplicate machine/timestamp events."
        )
    numeric_columns = [
        "target_output",
        "actual_output",
        "downtime_minutes",
        "cycle_time_minutes",
        "scrap_rate",
        "vibration_mm_s",
        "temperature_c",
        "machine_speed_rpm",
        "operating_hours",
        "material_shortage",
        "staffing_gap",
        "days_since_maintenance",
        "disruption_next_shift",
    ]
    for column in numeric_columns:
        if column in result.columns:
            result[column] = pd.to_numeric(result[column], errors="coerce")

    required_numeric = ["target_output", "actual_output", "disruption_next_shift"]
    invalid_required = result[required_numeric].isna().any(axis=1)
    if invalid_required.any():
        raise DatasetValidationError(
            f"Production data contains {int(invalid_required.sum())} rows with invalid "
            "required numeric values."
        )
    invalid_numeric = ~np.isfinite(result[numeric_columns].to_numpy(dtype=float))
    if invalid_numeric.any():
        raise DatasetValidationError(
            "Production data contains missing or non-finite numeric values."
        )
    if (result[["target_output", "actual_output", "downtime_minutes"]] < 0).any().any():
        raise DatasetValidationError("Production output and downtime cannot be negative.")
    if not result["disruption_next_shift"].isin([0, 1]).all():
        raise DatasetValidationError("Disruption labels must be binary values 0 or 1.")

    return result.sort_values(["timestamp", "machine_id"]).reset_index(drop=True), {
        "rows_before": before,
        "exact_duplicates_removed": exact_duplicates,
        "rows_after": len(result),
        "invalid_timestamps": invalid_timestamps,
    }


def validate_datasets(data_dir: Path, read_data: bool = True) -> dict[str, Any]:
    datasets: dict[str, pd.DataFrame] = {}
    for filename, required_columns in DATASET_COLUMNS.items():
        path = data_dir / filename
        if not path.is_file():
            raise DatasetValidationError(f"Required dataset {filename} was not found.")
        if not read_data:
            continue
        try:
            frame = pd.read_csv(path)
        except (OSError, pd.errors.ParserError, UnicodeDecodeError) as exc:
            raise DatasetValidationError(f"Unable to read {filename}: {exc}") from exc
        missing = required_columns.difference(frame.columns)
        if missing:
            raise DatasetValidationError(
                f"{filename} is missing columns: {', '.join(sorted(missing))}"
            )
        if frame.empty:
            raise DatasetValidationError(f"Required dataset {filename} is empty.")
        if "timestamp" in frame.columns:
            timestamps = pd.to_datetime(frame["timestamp"], utc=True, errors="coerce")
            if timestamps.isna().any():
                raise DatasetValidationError(
                    f"{filename} contains {int(timestamps.isna().sum())} invalid timestamps."
                )
        if filename in {"machines.csv", "inventory.csv"}:
            key = "machine_id" if filename == "machines.csv" else "material_id"
            if frame[key].duplicated().any():
                raise DatasetValidationError(f"{filename} contains duplicate {key} values.")
        if filename == "orders.csv" and frame["order_id"].duplicated().any():
            raise DatasetValidationError("orders.csv contains duplicate order IDs.")
        if filename == "quality.csv" and frame["inspection_id"].duplicated().any():
            raise DatasetValidationError("quality.csv contains duplicate inspection IDs.")
        if filename == "maintenance.csv" and frame["maintenance_id"].duplicated().any():
            raise DatasetValidationError("maintenance.csv contains duplicate maintenance IDs.")
        if filename == "maintenance.csv":
            maintenance_at = pd.to_datetime(
                frame["last_service_at"], utc=True, errors="coerce"
            )
            if maintenance_at.isna().any():
                raise DatasetValidationError("maintenance.csv contains invalid service timestamps.")
        numeric_columns = {
            "machines.csv": ["rated_speed_rpm", "planned_output_per_hour"],
            "maintenance.csv": ["days_since_maintenance"],
            "inventory.csv": [
                "quantity_on_hand",
                "quantity_allocated",
                "reorder_point",
                "supplier_lead_time_days",
                "unit_cost_usd",
            ],
            "quality.csv": ["inspected_units", "defect_count", "scrap_rate"],
            "orders.csv": ["quantity", "unit_margin_usd", "late_penalty_usd"],
        }.get(filename, [])
        for column in numeric_columns:
            values = pd.to_numeric(frame[column], errors="coerce")
            if values.isna().any() or not np.isfinite(values.to_numpy(dtype=float)).all():
                raise DatasetValidationError(
                    f"{filename} contains invalid numeric values in {column}."
                )
        datasets[filename] = frame

    if not read_data:
        return {"ready": True, "files": len(DATASET_COLUMNS)}

    machines = datasets["machines.csv"]
    production, production_report = preprocess_production(
        datasets["production.csv"]
    )
    machine_ids = set(machines["machine_id"].astype(str))
    production_ids = set(production["machine_id"].astype(str))
    unknown_machines = production_ids.difference(machine_ids)
    if unknown_machines:
        raise DatasetValidationError(
            f"Production references unknown machines: {', '.join(sorted(unknown_machines))}"
        )
    machine_lines = machines.set_index("machine_id")["line_id"].astype(str).to_dict()
    machine_line_mismatches = production.apply(
        lambda row: machine_lines.get(str(row["machine_id"])) != str(row["line_id"]),
        axis=1,
    )
    if machine_line_mismatches.any():
        raise DatasetValidationError(
            f"Production line assignment mismatches found in "
            f"{int(machine_line_mismatches.sum())} observations."
        )
    for filename in ("maintenance.csv", "quality.csv"):
        references = set(datasets[filename]["machine_id"].astype(str))
        unknown = references.difference(machine_ids)
        if unknown:
            raise DatasetValidationError(
                f"{filename} references unknown machines: {', '.join(sorted(unknown))}"
            )
    quality_lines = datasets["quality.csv"].merge(
        machines[["machine_id", "line_id"]],
        on="machine_id",
        how="left",
        suffixes=("_inspection", "_machine"),
        validate="many_to_one",
    )
    if (
        quality_lines["line_id_inspection"].astype(str)
        != quality_lines["line_id_machine"].astype(str)
    ).any():
        raise DatasetValidationError("Quality inspection line assignments mismatch their machines.")

    inventory_ids = set(datasets["inventory.csv"]["material_id"].astype(str))
    machine_materials = set(machines["material_id"].astype(str))
    if machine_materials.difference(inventory_ids):
        raise DatasetValidationError("A machine references a material absent from inventory.")

    line_ids = set(machines["line_id"].astype(str))
    order_lines = set(datasets["orders.csv"]["line_id"].astype(str))
    if order_lines.difference(line_ids):
        raise DatasetValidationError("An order references a production line with no machines.")
    if (
        pd.to_numeric(datasets["inventory.csv"]["quantity_allocated"], errors="coerce")
        > pd.to_numeric(datasets["inventory.csv"]["quantity_on_hand"], errors="coerce")
    ).any():
        raise DatasetValidationError("Allocated inventory cannot exceed on-hand quantity.")
    if (
        pd.to_numeric(datasets["inventory.csv"]["quantity_on_hand"], errors="coerce") < 0
    ).any() or (
        pd.to_numeric(datasets["inventory.csv"]["quantity_allocated"], errors="coerce") < 0
    ).any():
        raise DatasetValidationError("Inventory quantities cannot be negative.")
    if (
        pd.to_numeric(datasets["machines.csv"]["rated_speed_rpm"], errors="coerce") <= 0
    ).any() or (
        pd.to_numeric(
            datasets["machines.csv"]["planned_output_per_hour"], errors="coerce"
        ) <= 0
    ).any():
        raise DatasetValidationError("Machine rated speed and planned output must be positive.")
    if (
        pd.to_numeric(datasets["inventory.csv"]["reorder_point"], errors="coerce") < 0
    ).any() or (
        pd.to_numeric(
            datasets["inventory.csv"]["supplier_lead_time_days"], errors="coerce"
        ) <= 0
    ).any():
        raise DatasetValidationError("Inventory reorder points and lead times are invalid.")
    quality = datasets["quality.csv"]
    if (
        pd.to_numeric(quality["inspected_units"], errors="coerce") <= 0
    ).any() or (
        pd.to_numeric(quality["defect_count"], errors="coerce") < 0
    ).any() or (
        pd.to_numeric(quality["defect_count"], errors="coerce")
        > pd.to_numeric(quality["inspected_units"], errors="coerce")
    ).any():
        raise DatasetValidationError("Quality counts must be non-negative and defects cannot exceed inspected units.")
    if not pd.to_numeric(quality["scrap_rate"], errors="coerce").between(0.0, 1.0).all():
        raise DatasetValidationError("Quality scrap rates must be between zero and one.")
    if not production["scrap_rate"].between(0.0, 1.0).all():
        raise DatasetValidationError("Production scrap rates must be between zero and one.")
    if (pd.to_numeric(datasets["orders.csv"]["quantity"], errors="coerce") <= 0).any():
        raise DatasetValidationError("Customer order quantities must be positive.")
    if pd.to_datetime(
        datasets["orders.csv"]["due_at"], utc=True, errors="coerce"
    ).isna().any():
        raise DatasetValidationError("orders.csv contains invalid due timestamps.")

    return {
        "ready": True,
        "machines": len(machines),
        "production_observations": len(production),
        "production_labels": production["disruption_next_shift"].value_counts().to_dict(),
        "production_preprocessing": production_report,
        "cross_file_checks": "passed",
    }
