from sqlalchemy.orm import Session

from app.models.entities import AuditLog, User


def log_audit(
    db: Session,
    *,
    action: str,
    target_type: str,
    target_id: str = "",
    actor: User | None = None,
    detail: dict | None = None,
) -> AuditLog:
    entry = AuditLog(
        actor_id=actor.id if actor else None,
        actor_username=actor.username if actor else "system",
        action=action,
        target_type=target_type,
        target_id=str(target_id),
        detail=detail or {},
    )
    db.add(entry)
    return entry
