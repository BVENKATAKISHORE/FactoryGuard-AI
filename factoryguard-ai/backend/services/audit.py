"""Append audit events for consequential decisions and configuration changes."""

import json
from typing import Any

from sqlalchemy.orm import Session

from backend.models import AuditLog


def record_audit(
    db: Session,
    actor: str,
    action: str,
    target_type: str,
    target_id: str,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    record = AuditLog(
        actor_username=actor,
        action=action,
        target_type=target_type,
        target_id=target_id,
        details_json=json.dumps(details or {}, sort_keys=True),
    )
    db.add(record)
    return record
