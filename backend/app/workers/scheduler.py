"""Periodic work: nightly security patch checks and Error Twin expiry (reaping)."""
from __future__ import annotations

import logging
import shutil
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..config import get_settings
from ..database import SessionLocal
from ..models import ACTIVE_STATUSES, Project, RepairJob, TwinEnvironment
from ..security import sign_record

settings = get_settings()
log = logging.getLogger("fixdelivery.scheduler")
_stop = threading.Event()


def _aware(dt):
    return dt.replace(tzinfo=timezone.utc) if dt and dt.tzinfo is None else dt


def reap_twins(db) -> int:
    """Destroy twins that outlived their TTL (e.g. after a crash)."""
    now = datetime.now(timezone.utc)
    n = 0
    for tw in db.query(TwinEnvironment).filter(TwinEnvironment.status.in_(["creating", "ready"])).all():
        if tw.expires_at and _aware(tw.expires_at) < now:
            ws = Path(tw.workspace_path)
            shutil.rmtree(ws.parent, ignore_errors=True)
            record = {"twin_id": tw.twin_id, "job_id": tw.job_id, "reason": "ttl_expired",
                      "workspace_removed": not ws.exists(), "destroyed_at": now.isoformat()}
            record["signature"] = sign_record(record)
            tw.status, tw.destroyed_at, tw.deletion_record = "destroyed", now, record
            n += 1
    db.commit()
    return n


def run_nightly(db) -> list[str]:
    from ..services.patch_service import create_patch_job
    from ..workers.queue import enqueue_job

    now = datetime.now(timezone.utc)
    started = []
    for p in db.query(Project).filter(Project.nightly_patch_enabled.is_(True)).all():
        last = _aware(p.last_patch_run_at)
        if now.hour != p.nightly_patch_hour or (last and now - last < timedelta(hours=20)):
            continue
        busy = db.query(RepairJob).filter(RepairJob.project_id == p.id, RepairJob.job_type == "security_patch",
                                          RepairJob.status.in_([s.value for s in ACTIVE_STATUSES])).count()
        if busy:
            continue
        job = create_patch_job(db, p, trigger="nightly schedule")
        enqueue_job(job.id)
        started.append(job.id)
    return started


def tick() -> None:
    db = SessionLocal()
    try:
        reaped = reap_twins(db)
        started = run_nightly(db)
        from ..services.retention import sweep_retention

        deleted = sweep_retention(db)
        if reaped or started or deleted:
            log.info("scheduler: reaped %s twins, started %s patch jobs, deleted data with certificates %s",
                     reaped, len(started), deleted)
    except Exception:
        log.exception("scheduler tick failed")
    finally:
        db.close()


def start_background_scheduler() -> threading.Thread | None:
    if not settings.scheduler_enabled or settings.task_backend == "celery":
        return None

    def loop():
        while not _stop.wait(settings.scheduler_poll_seconds):
            tick()

    t = threading.Thread(target=loop, name="fd-scheduler", daemon=True)
    t.start()
    return t


def stop_background_scheduler() -> None:
    _stop.set()
