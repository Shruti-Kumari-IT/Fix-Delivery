from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import TypeAdapter, ValidationError
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..deps import get_current_user, get_owned_project
from ..models import Issue, RepairJob, User
from ..schemas import CATEGORIES, SEVERITIES, TIERS
from ..serializers import issue_out, job_summary
from ..services.demo_scenarios import SCENARIOS
from ..services.events import audit
from ..services.jobs import add_event, job_notify
from ..workers.queue import enqueue_job

router = APIRouter(prefix="/api", tags=["issues"])
settings = get_settings()

IMAGE_MAGIC = {b"\x89PNG\r\n\x1a\n": ".png", b"\xff\xd8\xff": ".jpg", b"RIFF": ".webp", b"GIF8": ".gif"}
LOG_EXT = {".log", ".txt", ".json", ".out"}


def _validate(adapter, value, field):
    try:
        return TypeAdapter(adapter).validate_python(value)
    except ValidationError:
        raise HTTPException(422, f"Invalid {field}")


@router.get("/demo/scenarios")
def demo_scenarios():
    return SCENARIOS


@router.post("/issues", status_code=201)
async def create_issue(
    project_id: int = Form(...),
    title: str = Form(..., min_length=3, max_length=300),
    description: str = Form("", max_length=10_000),
    error_log: str = Form("", max_length=100_000),
    repro_test: str = Form("", max_length=30_000),
    severity: str = Form("medium"),
    category: str = Form("runtime"),
    tier: str = Form("standard"),
    attachments: list[UploadFile] = File(default=[]),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = get_owned_project(project_id, user, db)
    if settings.require_email_verification and not user.email_verified:
        raise HTTPException(403, "Please confirm your email address first. Use 'Resend confirmation email' in the banner at the top.")
    severity = _validate(SEVERITIES, severity, "severity")
    category = _validate(CATEGORIES, category, "category")
    tier = _validate(TIERS, tier, "tier")
    if project.data_deleted_at:
        raise HTTPException(400, "This project's data was deleted. Upload the code again to report a new issue.")
    if not project.storage_path:
        raise HTTPException(400, "This project has no source code yet. Upload a ZIP or import from GitHub first.")
    if len(attachments) > 6:
        raise HTTPException(400, "At most 6 attachments")
    if repro_test.strip():
        from ..services.twin.fix_guard import FixRejected, validate_repro_test

        try:
            validate_repro_test(repro_test)
        except FixRejected as e:
            raise HTTPException(400, f"Reproduction test: {e}") from e

    issue = Issue(project_id=project.id, owner_id=user.id, title=title.strip(), description=description.strip(),
                  error_log=error_log, repro_test=repro_test.strip(), severity=severity, category=category, tier=tier, attachments=[])
    db.add(issue)
    db.commit()

    stored, appended_logs = [], []
    adir = Path(settings.storage_dir) / "attachments" / str(issue.id)
    for up in attachments:
        if not up.filename:
            continue
        data = await up.read(5 * 1024 * 1024 + 1)
        if len(data) > 5 * 1024 * 1024:
            raise HTTPException(413, f"{up.filename} is larger than 5 MB")
        ext = Path(up.filename).suffix.lower()
        kind, safe_ext = None, None
        for magic, e in IMAGE_MAGIC.items():
            if data.startswith(magic):
                kind, safe_ext = "screenshot", e
                break
        if not kind and ext in LOG_EXT:
            try:
                text = data.decode("utf-8")
            except UnicodeDecodeError:
                raise HTTPException(400, f"{up.filename} is not a UTF-8 text log")
            kind, safe_ext = "log", ".txt"
            appended_logs.append(f"\n--- attached log: {Path(up.filename).name} ---\n{text[:50_000]}")
        if not kind:
            raise HTTPException(400, f"{up.filename}: only PNG/JPG/WEBP/GIF screenshots and .log/.txt/.json logs are accepted")
        adir.mkdir(parents=True, exist_ok=True)
        name = uuid.uuid4().hex + safe_ext  # never trust the client's filename on disk
        (adir / name).write_bytes(data)
        stored.append({"name": Path(up.filename).name[:120], "stored": name, "size": len(data), "kind": kind})
    issue.attachments = stored
    if appended_logs:
        issue.error_log = (issue.error_log + "".join(appended_logs))[:150_000]

    job = RepairJob(job_type="repair", issue_id=issue.id, project_id=project.id, owner_id=user.id)
    db.add(job)
    db.commit()
    add_event(db, job, f"Issue submitted ({tier} tier). Repair job {job.id} created.", stage="SUBMITTED",
              details={"attachments": len(stored)})
    job_notify(db, job, f"Issue received: {job.id}", f"'{issue.title}' is queued for analysis.", "success")
    audit(db, "issue.submitted", user.id, "job", job.id, {"project": project.id, "category": category})
    backend = enqueue_job(job.id)
    return {"issue": issue_out(issue), "job": job_summary(job), "queue": backend}


@router.get("/issues")
def list_issues(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    issues = db.query(Issue).filter(Issue.owner_id == user.id).order_by(Issue.created_at.desc()).limit(200).all()
    return [issue_out(i) for i in issues]


@router.get("/issues/{issue_id}/attachments/{stored}")
def get_attachment(issue_id: int, stored: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    issue = db.get(Issue, issue_id)
    if not issue or (issue.owner_id != user.id and user.role != "admin"):
        raise HTTPException(404, "Not found")
    match = next((a for a in issue.attachments or [] if a.get("stored") == stored), None)
    if not match:
        raise HTTPException(404, "Not found")
    return FileResponse(Path(settings.storage_dir) / "attachments" / str(issue_id) / match["stored"],
                        filename=match["name"])
