"""Repair-job state transitions, timeline events and notifications."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from ..models import JobEvent, JobStatus, RepairJob, TERMINAL_STATUSES
from .events import notify

STAGE_PROGRESS = {
    JobStatus.SUBMITTED: 5,
    JobStatus.ANALYZING: 15,
    JobStatus.TWIN_CREATED: 30,
    JobStatus.REPRODUCING: 45,
    JobStatus.FIX_GENERATED: 65,
    JobStatus.TESTING: 80,
    JobStatus.VERIFIED: 92,
    JobStatus.WAITING_FOR_APPROVAL: 95,
    JobStatus.APPROVED: 97,
    JobStatus.PR_CREATED: 99,
    JobStatus.COMPLETED: 100,
    JobStatus.REJECTED: 100,
    JobStatus.NEEDS_INVESTIGATION: 100,
    JobStatus.FAILED: 100,
}

# Allowed transitions guard against out-of-order updates (e.g. approving a job that never verified).
ALLOWED = {
    JobStatus.SUBMITTED: {JobStatus.ANALYZING, JobStatus.FAILED},
    JobStatus.ANALYZING: {JobStatus.TWIN_CREATED, JobStatus.NEEDS_INVESTIGATION, JobStatus.FAILED, JobStatus.COMPLETED},
    JobStatus.TWIN_CREATED: {JobStatus.REPRODUCING, JobStatus.NEEDS_INVESTIGATION, JobStatus.FAILED},
    JobStatus.REPRODUCING: {JobStatus.FIX_GENERATED, JobStatus.NEEDS_INVESTIGATION, JobStatus.FAILED},
    JobStatus.FIX_GENERATED: {JobStatus.TESTING, JobStatus.FAILED},
    JobStatus.TESTING: {JobStatus.VERIFIED, JobStatus.FAILED, JobStatus.FIX_GENERATED},
    JobStatus.VERIFIED: {JobStatus.WAITING_FOR_APPROVAL},
    JobStatus.WAITING_FOR_APPROVAL: {JobStatus.APPROVED, JobStatus.REJECTED},
    JobStatus.APPROVED: {JobStatus.PR_CREATED, JobStatus.COMPLETED},
    JobStatus.PR_CREATED: {JobStatus.COMPLETED},
    JobStatus.NEEDS_INVESTIGATION: {JobStatus.SUBMITTED},
    JobStatus.FAILED: {JobStatus.SUBMITTED},
    JobStatus.REJECTED: set(),
    JobStatus.COMPLETED: set(),
}


class InvalidTransition(RuntimeError):
    pass


def add_event(db: Session, job: RepairJob, message: str, level: str = "info", stage: str = "", details: dict | None = None,
              commit: bool = True) -> None:
    db.add(JobEvent(job_id=job.id, status=job.status, stage=stage or job.status, level=level, message=message,
                    details=details or {}))
    if commit:
        db.commit()


def set_status(db: Session, job: RepairJob, status: JobStatus, message: str, level: str = "info",
               details: dict | None = None) -> None:
    current = JobStatus(job.status)
    if status != current and status not in ALLOWED[current]:
        raise InvalidTransition(f"{current.value} -> {status.value} is not allowed")
    job.status = status.value
    job.progress = STAGE_PROGRESS.get(status, job.progress)
    now = datetime.now(timezone.utc)
    if status == JobStatus.ANALYZING and not job.started_at:
        job.started_at = now
    if status in TERMINAL_STATUSES or status == JobStatus.WAITING_FOR_APPROVAL:
        if not job.finished_at:
            job.finished_at = now
            start = job.started_at or job.created_at
            if start.tzinfo is None:
                start = start.replace(tzinfo=timezone.utc)
            job.duration_seconds = round((now - start).total_seconds(), 2)
    add_event(db, job, message, level=level, stage=status.value, details=details, commit=False)
    db.commit()


EMAIL_KINDS = ("Approval required", "needs human review", "repair failed", "Pull request created", "Payment confirmed",
               "Security patch ready")


PHONE_KINDS = ("Approval required", "needs human review", "repair failed", "Security patch ready", "Payment confirmed")


def job_notify(db: Session, job: RepairJob, title: str, message: str, kind: str = "info") -> None:
    notify(db, job.owner_id, title, message, kind=kind, link=f"/app/jobs/{job.id}")
    if any(k.lower() in title.lower() for k in PHONE_KINDS):
        from ..config import get_settings
        from ..models import User
        from .messaging import alert_user

        base = get_settings().app_base_url.rstrip("/")
        short = "Your verified fix is ready for approval" if "approval required" in title.lower() else title
        alert_user(db.get(User, job.owner_id), f"Fix Delivery: {short} ({job.id}). {message[:160]} {base}/app/jobs/{job.id}")
    if any(k.lower() in title.lower() for k in EMAIL_KINDS):
        from ..config import get_settings
        from ..models import User
        from . import email as mailer

        user = db.get(User, job.owner_id)
        if user and user.is_active:
            base = get_settings().app_base_url.rstrip("/")
            mailer.send(user.email, f"[Fix Delivery] {title}", title, [message, f"Repair job: {job.id}"],
                        button=("Open in Fix Delivery", f"{base}/app/jobs/{job.id}"))
