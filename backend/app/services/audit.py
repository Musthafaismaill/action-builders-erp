from datetime import date, datetime
from decimal import Decimal
from sqlalchemy.orm import Session

from app.models import AuditEvent


def to_json_safe(obj):
    if obj is None:
        return None
    if isinstance(obj, dict):
        return {k: to_json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [to_json_safe(v) for v in obj]
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    if isinstance(obj, Decimal):
        return float(obj)
    if hasattr(obj, "__table__"):
        return {c.name: to_json_safe(getattr(obj, c.name)) for c in obj.__table__.columns}
    return obj


def record_audit_event(
    db: Session,
    actor_id: int | None,
    action: str,
    entity_type: str,
    entity_id: int,
    before_obj=None,
    after_obj=None,
):
    ev = AuditEvent(
        actor_id=actor_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        before_json=to_json_safe(before_obj),
        after_json=to_json_safe(after_obj),
        event_at_utc=datetime.utcnow(),
    )
    db.add(ev)
    return ev
