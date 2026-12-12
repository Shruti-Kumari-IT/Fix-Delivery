from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..deps import get_current_user, get_owned_project
from ..models import DeletionCertificate, GitHubConnection, Issue, JobStatus, Project, RepairJob, SecurityScan, User
from ..schemas import GithubImportIn, NightlyIn, ProjectIn
from ..security import decrypt_secret, verify_record
from ..serializers import issue_out, job_summary, project_out, scan_out
from ..services.events import audit, notify
from ..services.github.client import GitHubClient, GitHubError
from ..services.storage import (
    DEMO_ROOT, UnsafeArchiveError, copy_tree_filtered, extract_zip_safely, file_tree, inspect_project, project_dir,
    read_text, safe_join,
)

from ..services.retention import (POLICIES, certificate_out, certificate_pdf, certificate_record,  # noqa: E402
                                  deletion_due_at, has_active_jobs, purge_project_data)
from ..services.vault import seal, source_workspace  # noqa: E402

router = APIRouter(prefix="/api/projects", tags=["projects"])
settings = get_settings()


def _apply_inspection(p: Project, root: Path) -> dict:
    info = inspect_project(root)
    p.file_count, p.total_lines = info["file_count"], info["total_lines"]
    if p.framework in ("unknown", "python") and info["framework"] != "python":
        p.framework = info["framework"]
    p.storage_path = str(root)
    return info


def _health(db: Session, p: Project) -> dict:
    jobs = db.query(RepairJob).filter(RepairJob.project_id == p.id).all()
    open_issues = sum(1 for j in jobs if j.status not in {"COMPLETED", "REJECTED"})
    latest_scan = db.query(SecurityScan).filter(SecurityScan.project_id == p.id).order_by(SecurityScan.id.desc()).first()
    score = 100
    score -= min(40, 10 * sum(1 for j in jobs if j.status in {"FAILED", "NEEDS_INVESTIGATION"}))
    score -= min(30, 5 * sum(1 for j in jobs if j.status in {"WAITING_FOR_APPROVAL", "ANALYZING", "TESTING"}))
    if latest_scan:
        c = latest_scan.counts or {}
        score -= min(30, 8 * c.get("critical", 0) + 4 * c.get("high", 0) + 1 * c.get("medium", 0))
    return {"score": max(0, score), "open_items": open_issues,
            "security": scan_out(latest_scan, full=False) if latest_scan else None}


@router.get("")
def list_projects(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    projects = db.query(Project).filter(Project.owner_id == user.id).order_by(Project.created_at.desc()).all()
    counts = dict(db.query(RepairJob.project_id, func.count()).filter(RepairJob.owner_id == user.id)
                  .group_by(RepairJob.project_id).all())
    return [project_out(p, {"job_count": counts.get(p.id, 0)}) for p in projects]


@router.post("", status_code=201)
def create_project(body: ProjectIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = Project(owner_id=user.id, name=body.name.strip(), description=body.description.strip(),
                language=body.language, framework=body.framework)
    db.add(p)
    db.commit()
    audit(db, "project.created", user.id, "project", p.id, {"name": p.name})
    return project_out(p)


@router.post("/demo", status_code=201)
def create_demo_project(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Copy the bundled ShopKart demo app (with 3 seeded bugs) into a new project for this user."""
    src = DEMO_ROOT / "shopkart"
    p = Project(owner_id=user.id, name="ShopKart (demo)", framework="fastapi", source_type="demo", is_demo=True,
                description="Demo FastAPI shop with three intentionally seeded bugs: wrong discount response, "
                            "database column error, and a crash on coupon: null.")
    db.add(p)
    db.commit()
    root = project_dir(p.id)
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)
    copy_tree_filtered(src, root)
    _apply_inspection(p, root)
    db.commit()
    audit(db, "project.demo_created", user.id, "project", p.id)
    notify(db, user.id, "Demo project ready", "ShopKart was added. Report one of its three demo issues to start a repair.",
           kind="success", link=f"/app/projects/{p.id}")
    return project_out(p)


@router.get("/{project_id}")
def get_project(project_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = get_owned_project(project_id, user, db)
    jobs = db.query(RepairJob).filter(RepairJob.project_id == p.id).order_by(RepairJob.created_at.desc()).limit(50).all()
    issues = db.query(Issue).filter(Issue.project_id == p.id).order_by(Issue.created_at.desc()).limit(20).all()
    deps, files = [], []
    if p.storage_path:
        with source_workspace(p) as root:
            if (root / "requirements.txt").exists():
                deps = [l.strip() for l in read_text(root / "requirements.txt").splitlines()
                        if l.strip() and not l.startswith("#")]
            files = file_tree(root, 300) if root.exists() else []
    cert = (db.query(DeletionCertificate).filter(DeletionCertificate.project_id == p.id)
            .order_by(DeletionCertificate.id.desc()).first())
    due = deletion_due_at(db, p)
    return project_out(p, {
        "retention": {"policy": p.retention_policy or "keep", "options": POLICIES, "due_at": due.isoformat() if due else None,
                      "grace_minutes": settings.retention_grace_minutes, "certificate": certificate_out(cert)},
        "jobs": [job_summary(j) for j in jobs],
        "issues": [issue_out(i) for i in issues],
        "health": _health(db, p),
        "files": files,
        "dependencies": deps,
        "stats": {
            "total_jobs": len(jobs),
            "verified": sum(1 for j in jobs if j.status in {"WAITING_FOR_APPROVAL", "APPROVED", "PR_CREATED", "COMPLETED"}),
            "failed": sum(1 for j in jobs if j.status in {"FAILED", "NEEDS_INVESTIGATION"}),
        },
    })


@router.get("/{project_id}/file")
def get_file(project_id: int, path: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = get_owned_project(project_id, user, db)
    if not p.storage_path:
        raise HTTPException(404, "Project has no source code")
    with source_workspace(p) as root:
        try:
            f = safe_join(root, path)
        except UnsafeArchiveError:
            raise HTTPException(400, "Invalid path")
        if not f.is_file():
            raise HTTPException(404, "File not found")
        return {"path": path, "content": read_text(f, 200_000)}


@router.post("/{project_id}/upload")
async def upload_zip(project_id: int, file: UploadFile = File(...), user: User = Depends(get_current_user),
                     db: Session = Depends(get_db)):
    p = get_owned_project(project_id, user, db)
    if p.is_demo:
        raise HTTPException(400, "Demo projects cannot be replaced; create a new project for your own code.")
    if not (file.filename or "").lower().endswith(".zip"):
        raise HTTPException(400, "Please upload a .zip archive")
    max_bytes = settings.max_upload_mb * 1024 * 1024
    with tempfile.TemporaryDirectory() as tmp:
        tmp_zip = Path(tmp) / "upload.zip"
        size = 0
        with open(tmp_zip, "wb") as out:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > max_bytes:
                    raise HTTPException(413, f"Archive larger than {settings.max_upload_mb} MB")
                out.write(chunk)
        root = project_dir(p.id)
        try:
            result = extract_zip_safely(tmp_zip, root)
        except UnsafeArchiveError as e:
            audit(db, "project.upload_rejected", user.id, "project", p.id, {"reason": str(e)}, security=True)
            raise HTTPException(400, f"Archive rejected: {e}")
    info = _apply_inspection(p, root)
    p.source_type = "zip"
    p.data_deleted_at = None
    sealed = seal(p, root)
    db.commit()
    audit(db, "project.uploaded", user.id, "project", p.id,
          {"files": result["extracted"], "skipped": result["skipped"][:20], "bytes": result["bytes"],
           "encrypted_at_rest": True, "vault_files": sealed["files"]}, security=True)
    return project_out(p, {"upload": result, "inspection": info})


@router.post("/{project_id}/github")
def import_github(project_id: int, body: GithubImportIn, user: User = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    p = get_owned_project(project_id, user, db)
    if p.is_demo:
        raise HTTPException(400, "Demo projects cannot be connected to GitHub")
    conn = db.query(GitHubConnection).filter(GitHubConnection.user_id == user.id).first()
    token = decrypt_secret(conn.encrypted_token) if conn else None
    if not token:
        raise HTTPException(400, "Connect your GitHub account first (Settings > Integrations)")
    gh = GitHubClient(token)
    try:
        repo = gh.repo(body.repo)
        branch = body.branch or repo["default_branch"]
        with tempfile.TemporaryDirectory() as tmp:
            zp = Path(tmp) / "repo.zip"
            gh.download_zip(body.repo, branch, zp)
            root = project_dir(p.id)
            result = extract_zip_safely(zp, root)
    except (GitHubError, UnsafeArchiveError) as e:
        raise HTTPException(400, str(e))
    info = _apply_inspection(p, root)
    p.source_type, p.github_repo, p.github_branch = "github", body.repo, branch
    p.data_deleted_at = None
    seal(p, root)
    db.commit()
    audit(db, "project.github_imported", user.id, "project", p.id, {"repo": body.repo, "branch": branch,
                                                                     "files": result["extracted"]}, security=True)
    return project_out(p, {"upload": result, "inspection": info})


@router.patch("/{project_id}/nightly")
def set_nightly(project_id: int, body: NightlyIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = get_owned_project(project_id, user, db)
    p.nightly_patch_enabled, p.nightly_patch_hour = body.enabled, body.hour
    db.commit()
    audit(db, "project.nightly_patch", user.id, "project", p.id, {"enabled": body.enabled, "hour": body.hour})
    return project_out(p)


@router.delete("/{project_id}")
def delete_project(project_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = get_owned_project(project_id, user, db)
    active = db.query(RepairJob).filter(RepairJob.project_id == p.id, RepairJob.status.in_(
        [JobStatus.ANALYZING.value, JobStatus.TWIN_CREATED.value, JobStatus.REPRODUCING.value,
         JobStatus.FIX_GENERATED.value, JobStatus.TESTING.value])).count()
    if active:
        raise HTTPException(409, "This project has repair jobs in progress. Wait for them to finish.")
    cert = purge_project_data(db, p, reason="project_deleted", actor=user)
    db.delete(p)
    db.commit()
    audit(db, "project.deleted", user.id, "project", project_id, {"certificate": cert.number}, security=True)
    return {"ok": True, "certificate": certificate_out(cert)}


class RetentionIn(BaseModel):
    policy: str


@router.patch("/{project_id}/retention")
def set_retention(project_id: int, body: RetentionIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = get_owned_project(project_id, user, db)
    if body.policy not in POLICIES:
        raise HTTPException(400, f"Unknown policy; choose one of: {', '.join(POLICIES)}")
    p.retention_policy = body.policy
    db.commit()
    audit(db, "project.retention_policy", user.id, "project", p.id, {"policy": body.policy}, security=True)
    due = deletion_due_at(db, p)
    return {"policy": p.retention_policy, "due_at": due.isoformat() if due else None}


@router.post("/{project_id}/delete-data")
def delete_project_data(project_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Erase all code and data of this project now, keep the account history, and issue a signed certificate."""
    p = get_owned_project(project_id, user, db)
    if p.data_deleted_at:
        raise HTTPException(409, "This project's data has already been deleted")
    if has_active_jobs(db, p):
        raise HTTPException(409, "A repair job is still running for this project. Wait for it to finish.")
    cert = purge_project_data(db, p, reason="manual", actor=user)
    audit(db, "project.data_deleted", user.id, "project", p.id, {"certificate": cert.number}, security=True)
    return {"ok": True, "certificate": certificate_out(cert)}


def _owned_certificate(project_id: int, user: User, db: Session) -> DeletionCertificate:
    q = db.query(DeletionCertificate).filter(DeletionCertificate.project_id == project_id)
    if user.role != "admin":
        q = q.filter(DeletionCertificate.owner_id == user.id)
    cert = q.order_by(DeletionCertificate.id.desc()).first()
    if not cert:
        raise HTTPException(404, "No deletion certificate for this project")
    return cert


@router.get("/{project_id}/deletion-certificate")
def get_deletion_certificate(project_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cert = _owned_certificate(project_id, user, db)
    return {**certificate_out(cert), "signature_valid": verify_record(certificate_record(cert), cert.signature)}


@router.get("/{project_id}/deletion-certificate.pdf")
def get_deletion_certificate_pdf(project_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cert = _owned_certificate(project_id, user, db)
    return Response(certificate_pdf(db, cert), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{cert.number}.pdf"'})
