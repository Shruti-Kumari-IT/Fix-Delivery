"""Audit logging and in-app notifications."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from ..models import AuditLog, Notification


def audit(
    db: Session,
    action: str,
    user_id: int | None = None,
    entity_type: str = "",
    entity_id: Any = "",
    details: dict | None = None,
    ip: str = "",
    security: bool = False,
    commit: bool = True,
) -> None:
    db.add(
        AuditLog(
            user_id=user_id,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id),
            details=details or {},
            ip_address=ip,
            security_relevant=security,
        )
    )
    if commit:
        db.commit()


def notify(
    db: Session,
    user_id: int,
    title: str,
    message: str = "",
    kind: str = "info",
    link: str | None = None,
    commit: bool = True,
) -> None:
    db.add(Notification(user_id=user_id, title=title, message=message, kind=kind, link=link))
    if commit:
        db.commit()


_admin_alerts: dict[str, float] = {}


def notify_admins_once(db: Session, key: str, title: str, message: str, every_hours: float = 6) -> None:
    """Warn all admins about a platform problem, at most once per `every_hours` for the same key."""
    import time

    from ..models import User

    now = time.time()
    if now - _admin_alerts.get(key, 0) < every_hours * 3600:
        return
    _admin_alerts[key] = now
    for admin in db.query(User).filter(User.role == "admin", User.is_active.is_(True)).all():
        notify(db, admin.id, title, message, kind="warning", link="/app/admin", commit=False)
    db.commit()
