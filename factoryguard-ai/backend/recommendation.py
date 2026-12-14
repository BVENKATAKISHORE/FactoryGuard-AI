"""Evidence-based recommendation rules with explicit hypotheses and ownership."""

from typing import Any


def build_recommendations(
    machine: dict[str, Any],
    reading: dict[str, Any],
    maintenance: dict[str, Any],
    inventory: dict[str, Any],
    orders: list[dict[str, Any]],
    risk: dict[str, Any],
    impact: dict[str, Any],
) -> list[dict[str, Any]]:
    machine_id = str(machine["machine_id"])
    signals = {
        "temperature_c": float(reading.get("temperature_c") or 0.0),
        "vibration_mm_s": float(reading.get("vibration_mm_s") or 0.0),
        "scrap_rate": float(reading.get("scrap_rate") or 0.0),
        "downtime_minutes": float(reading.get("downtime_minutes") or 0.0),
        "staffing_gap": int(reading.get("staffing_gap") or 0),
    }
    candidates: list[dict[str, Any]] = []

    def add(
        problem: str,
        evidence: list[str],
        hypothesis: str,
        action: str,
        priority: str,
        department: str,
        benefit: str,
        cost: float | None = None,
        approval: bool = True,
    ) -> None:
        candidates.append(
            {
                "machine_id": machine_id,
                "action": action,
                "problem_identified": problem,
                "supporting_evidence": evidence,
                "root_cause_hypothesis": (
                    "Hypothesis only; verify on site before changing the operating plan. "
                    + hypothesis
                ),
                "priority": priority,
                "responsible_department": department,
                "expected_operational_benefit": benefit,
                "estimated_intervention_cost_usd": cost,
                "approval_required": approval,
                "approval_status": "PENDING" if approval else "NOT_REQUIRED",
                "explanation": (
                    f"Current business risk is {risk['risk_score']}/100. "
                    f"Estimated potential exposure is {impact['potential_financial_exposure']} "
                    f"{impact['currency']}; these values are synthetic scenario estimates."
                ),
                "status": "PROPOSED",
            }
        )

    if signals["temperature_c"] >= 82:
        add(
            "Machine temperature is above the demo operating threshold.",
            [f"Observed temperature: {signals['temperature_c']:.1f} °C"],
            "Cooling, lubrication, load, or sensor calibration could contribute.",
            "Inspect thermal condition and verify the temperature sensor.",
            "HIGH" if signals["temperature_c"] >= 88 else "MEDIUM",
            "Maintenance",
            "Confirm or rule out an abnormal thermal condition before continuing the planned run.",
        )
    if signals["vibration_mm_s"] >= 2.4:
        add(
            "Machine vibration is elevated relative to the generated baseline.",
            [f"Observed vibration: {signals['vibration_mm_s']:.2f} mm/s"],
            "Imbalance, looseness, wear, alignment, or sensor quality could contribute.",
            "Perform a vibration inspection and review the maintenance history.",
            "HIGH" if signals["vibration_mm_s"] >= 3.0 else "MEDIUM",
            "Maintenance",
            "Identify whether a mechanical inspection or planned maintenance is warranted.",
        )
    if bool(maintenance.get("maintenance_due")):
        add(
            "Preventive maintenance is marked due.",
            [
                f"Days since maintenance: {maintenance.get('days_since_maintenance')}",
                f"Work order status: {maintenance.get('work_order_status')}",
            ],
            "The scheduled maintenance interval may be contributing to equipment risk.",
            "Review the open work order and schedule qualified preventive maintenance.",
            "HIGH" if risk["risk_score"] >= 70 else "MEDIUM",
            "Maintenance",
            "Reduce uncertainty about asset condition by completing an authorized inspection.",
        )
    available = max(
        0.0,
        float(inventory.get("quantity_on_hand", 0))
        - float(inventory.get("quantity_allocated", 0)),
    )
    reorder = float(inventory.get("reorder_point", 0))
    if available < reorder:
        shortage = reorder - available
        unit_cost = inventory.get("unit_cost_usd")
        expedite_cost = (
            shortage * float(unit_cost) if unit_cost is not None else None
        )
        add(
            "Available material is below its recorded reorder point.",
            [
                f"Available quantity: {available:.1f}",
                f"Reorder point: {reorder:.1f}",
                f"Supplier lead time: {inventory.get('supplier_lead_time_days')} days",
            ],
            "Supplier lead time, consumption, or allocation may be constraining the line.",
            "Planner to verify allocations and evaluate an authorized material expedite.",
            "HIGH" if available <= 0 else "MEDIUM",
            "Planning and Procurement",
            "Avoid a material-driven line stop if supply and delivery timing permit.",
            expedite_cost,
        )
    if signals["scrap_rate"] >= 0.055:
        add(
            "Recent production scrap rate is elevated.",
            [f"Observed scrap rate: {signals['scrap_rate']:.1%}"],
            "Tool wear, process drift, incoming material, or measurement variation could contribute.",
            "Increase inspection sampling and contain suspect output pending quality review.",
            "HIGH" if signals["scrap_rate"] >= 0.075 else "MEDIUM",
            "Quality",
            "Bound quality exposure and provide evidence for corrective-action planning.",
        )
    if signals["downtime_minutes"] >= 30:
        add(
            "Recent unplanned downtime is elevated.",
            [f"Recorded downtime in the latest interval: {signals['downtime_minutes']:.0f} minutes"],
            "A recurring fault, changeover, upstream constraint, or reporting issue could contribute.",
            "Review downtime reason codes and hold a short maintenance/operations triage.",
            "HIGH" if signals["downtime_minutes"] >= 45 else "MEDIUM",
            "Plant Operations",
            "Identify whether the interruption is repeatable and prioritize a verified countermeasure.",
        )
    urgent_orders = [
        order for order in orders if str(order.get("priority", "")).lower() == "urgent"
    ]
    if urgent_orders:
        add(
            "Urgent customer orders share the affected production line.",
            [
                f"Urgent open orders on line: {len(urgent_orders)}",
                f"Orders with calculated delivery exposure: {impact['orders_at_delivery_risk']}",
            ],
            "The current line constraint may exceed available recovery capacity before due dates.",
            "Planner to review sequence and protect urgent orders within material and capacity limits.",
            "HIGH" if impact["orders_at_delivery_risk"] else "MEDIUM",
            "Production Planning",
            "Prioritize constrained capacity against documented due dates and order priorities.",
        )
    if signals["staffing_gap"] > 0:
        add(
            "Recorded shift staffing is below the modeled requirement.",
            [f"Staffing gap: {signals['staffing_gap']} qualified role(s)"],
            "Absence, qualification coverage, or shift allocation may explain the staffing gap.",
            "Escalate to the shift lead and verify qualified coverage before rescheduling work.",
            "HIGH" if signals["staffing_gap"] >= 2 else "MEDIUM",
            "Workforce Planning",
            "Restore qualified coverage or agree a feasible operating plan with supervision.",
        )

    if not candidates:
        candidates.append(
            {
                "machine_id": machine_id,
                "action": "Continue routine monitoring and scheduled checks.",
                "problem_identified": "No high-priority condition was found in the latest available signals.",
                "supporting_evidence": [f"Business risk score: {risk['risk_score']}/100"],
                "root_cause_hypothesis": "No root-cause hypothesis is warranted from the current signals.",
                "priority": "LOW",
                "responsible_department": "Plant Operations",
                "expected_operational_benefit": "Maintain visibility of asset and process trends.",
                "estimated_intervention_cost_usd": None,
                "approval_required": False,
                "approval_status": "NOT_REQUIRED",
                "explanation": "No intervention is recommended from the currently available inputs.",
                "status": "PROPOSED",
            }
        )

    priority_order = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
    candidates.sort(key=lambda item: priority_order[item["priority"]])
    return candidates


def compare_recommendations(
    orders,
    line_id: str,
    machine_id: str,
    risk_score: int,
) -> list[dict[str, Any]]:
    """Compatibility summary for the best scenario alternatives."""
    from backend.impact_analysis import estimate_line_impact

    baseline = estimate_line_impact(orders, line_id, machine_id, risk_score)
    baseline_impact = sum(item["estimated_financial_impact"] for item in baseline)
    return [
        {
            "machine_id": machine_id,
            "action": "no_action",
            "estimated_action_cost": None,
            "estimated_residual_impact": round(baseline_impact, 2),
            "estimated_net_benefit": None,
            "assumptions": "Baseline exposure is synthetic; unsupported intervention costs are not estimated.",
        }
    ]
