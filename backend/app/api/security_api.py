from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, get_owned_project
from ..models import ACTIVE_STATUSES, Project, RepairJob, SecurityScan, User
from ..serializers import job_summary, project_out, scan_out
from ..services.patch_service import create_patch_job, run_security_scan
from ..workers.queue import enqueue_job

router = APIRouter(prefix="/api/security", tags=["security"])


@router.post("/projects/{project_id}/scan")
def scan(project_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = get_owned_project(project_id, user, db)
    if not p.storage_path:
        raise HTTPException(400, "Project has no source code to scan")
    return scan_out(run_security_scan(db, p, "project"))


@router.get("/scans")
def scans(project_id: int | None = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    q = db.query(SecurityScan).filter(SecurityScan.owner_id == user.id)
    if project_id:
        q = q.filter(SecurityScan.project_id == project_id)
    return [scan_out(s, full=False) for s in q.order_by(SecurityScan.id.desc()).limit(100).all()]


@router.get("/scans/{scan_id}")
def get_scan(scan_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    s = db.get(SecurityScan, scan_id)
    if not s or (s.owner_id != user.id and user.role != "admin"):
        raise HTTPException(404, "Scan not found")
    return scan_out(s)


@router.post("/projects/{project_id}/patch")
def run_patch_now(project_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = get_owned_project(project_id, user, db)
    if not p.storage_path:
        raise HTTPException(400, "Project has no source code")
    busy = db.query(RepairJob).filter(RepairJob.project_id == p.id, RepairJob.job_type == "security_patch",
                                      RepairJob.status.in_([s.value for s in ACTIVE_STATUSES])).count()
    if busy:
        raise HTTPException(409, "A security patch check is already running for this project")
    job = create_patch_job(db, p, trigger="manual run")
    enqueue_job(job.id)
    return job_summary(job)


@router.get("/patch-dashboard")
def patch_dashboard(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    projects = db.query(Project).filter(Project.owner_id == user.id).all()
    out = []
    for p in projects:
        latest = db.query(SecurityScan).filter(SecurityScan.project_id == p.id).order_by(SecurityScan.id.desc()).first()
        jobs = (db.query(RepairJob).filter(RepairJob.project_id == p.id, RepairJob.job_type == "security_patch")
                .order_by(RepairJob.created_at.desc()).limit(5).all())
        out.append({"project": project_out(p), "latest_scan": scan_out(latest, full=False) if latest else None,
                    "patch_jobs": [job_summary(j) for j in jobs]})
    totals = {"critical": 0, "high": 0, "medium": 0, "low": 0}
    for row in out:
        if row["latest_scan"]:
            for k in totals:
                totals[k] += (row["latest_scan"]["counts"] or {}).get(k, 0)
    return {"projects": out, "totals": totals,
            "nightly_enabled": sum(1 for p in projects if p.nightly_patch_enabled)}
