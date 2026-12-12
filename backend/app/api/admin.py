from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import require_admin
from ..models import AIUsage, AuditLog, Issue, Project, RepairJob, SecurityScan, TwinEnvironment, User
from ..schemas import AdminUserUpdate
from ..serializers import iso, job_summary, project_out, scan_out, twin_out, user_out
from ..services.events import audit
from ..services.twin.runners import runner_status
from .dashboard import compute_stats

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/overview")
def overview(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    jobs = db.query(RepairJob).all()
    stats = compute_stats(jobs, db.query(Project).count(), db.query(Issue).count())
    stats["users"] = db.query(User).count()
    stats["active_twins"] = db.query(TwinEnvironment).filter(TwinEnvironment.status.in_(["creating", "ready"])).count()
    stats["twins_total"] = db.query(TwinEnvironment).count()
    stats["runner"] = runner_status()
    return stats


@router.get("/users")
def users(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    counts = dict(db.query(Project.owner_id, func.count()).group_by(Project.owner_id).all())
    jcounts = dict(db.query(RepairJob.owner_id, func.count()).group_by(RepairJob.owner_id).all())
    return [user_out(u) | {"projects": counts.get(u.id, 0), "jobs": jcounts.get(u.id, 0)}
            for u in db.query(User).order_by(User.id).all()]


@router.patch("/users/{user_id}")
def update_user(user_id: int, body: AdminUserUpdate, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "User not found")
    if u.id == admin.id and (body.is_active is False or body.role == "customer"):
        raise HTTPException(400, "You cannot disable or demote your own account")
    if body.role:
        u.role = body.role
    if body.is_active is not None:
        u.is_active = body.is_active
    db.commit()
    audit(db, "admin.user_updated", admin.id, "user", u.id, body.model_dump(exclude_none=True), security=True)
    return user_out(u)


@router.get("/projects")
def projects(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    owners = {u.id: u.email for u in db.query(User).all()}
    return [project_out(p, {"owner_email": owners.get(p.owner_id)}) for p in db.query(Project).order_by(Project.id.desc()).all()]


@router.get("/jobs")
def jobs(status: str | None = None, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    q = db.query(RepairJob)
    if status:
        q = q.filter(RepairJob.status.in_(status.split(",")))
    owners = {u.id: u.email for u in db.query(User).all()}
    return [job_summary(j) | {"owner_email": owners.get(j.owner_id), "error_message": j.error_message}
            for j in q.order_by(RepairJob.created_at.desc()).limit(300).all()]


@router.get("/twins")
def twins(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    return [twin_out(t) for t in db.query(TwinEnvironment).order_by(TwinEnvironment.id.desc()).limit(200).all()]


@router.get("/security-scans")
def security_scans(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    return [scan_out(s, full=False) for s in db.query(SecurityScan).order_by(SecurityScan.id.desc()).limit(200).all()]


@router.get("/audit-logs")
def audit_logs(security_only: bool = False, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    q = db.query(AuditLog)
    if security_only:
        q = q.filter(AuditLog.security_relevant.is_(True))
    emails = {u.id: u.email for u in db.query(User).all()}
    return [{"id": a.id, "user": emails.get(a.user_id), "action": a.action, "entity_type": a.entity_type,
             "entity_id": a.entity_id, "details": a.details, "ip": a.ip_address, "security": a.security_relevant,
             "created_at": iso(a.created_at)} for a in q.order_by(AuditLog.id.desc()).limit(300).all()]


@router.get("/ai-usage")
def ai_usage(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.query(AIUsage).all()
    by_provider: dict[str, dict] = {}
    for r in rows:
        d = by_provider.setdefault(r.provider, {"provider": r.provider, "calls": 0, "input_tokens": 0, "output_tokens": 0,
                                                "failures": 0, "mock": r.is_mock})
        d["calls"] += 1
        d["input_tokens"] += r.input_tokens
        d["output_tokens"] += r.output_tokens
        d["failures"] += 0 if r.success else 1
    by_purpose: dict[str, int] = {}
    for r in rows:
        by_purpose[r.purpose] = by_purpose.get(r.purpose, 0) + 1
    return {"total_calls": len(rows), "by_provider": list(by_provider.values()),
            "by_purpose": [{"purpose": k, "calls": v} for k, v in by_purpose.items()],
            "cloud_ai_calls": sum(1 for r in rows if r.provider == "llm")}


@router.post("/test-email")
def test_email(body: dict | None = None, admin: User = Depends(require_admin)):
    from ..services import email as mailer

    to = str((body or {}).get("to") or admin.email)
    try:
        mailer.send(to, "Fix Delivery test email", "Email is working",
                    ["This is a test message from your Fix Delivery installation."], background=False)
    except mailer.EmailError as e:
        raise HTTPException(502, f"Sending failed: {e}")
    return {"ok": True, "to": to, **mailer.status()}


@router.post("/users/{user_id}/resend-verification")
def admin_resend_verification(user_id: int, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    from ..services import email as mailer
    from .auth import _base_url, send_verification

    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "User not found")
    if u.email_verified:
        return {"ok": True, "already_verified": True}
    try:
        send_verification(u, _base_url(request), db, background=False)
    except mailer.EmailError as e:
        raise HTTPException(502, f"Sending failed: {e}")
    return {"ok": True, "to": u.email}
