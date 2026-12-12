from __future__ import annotations

import io
import json
import re
import zipfile
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse, StreamingResponse
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, get_owned_job
from ..models import ApprovalRecord, GitHubConnection, JobStatus, RepairJob, User
from ..schemas import ApproveIn, RejectIn
from ..security import decrypt_secret
from ..serializers import job_detail, job_summary
from ..services.events import audit
from ..services.github.client import GitHubClient, GitHubError
from ..services.jobs import add_event, job_notify, set_status
from ..services.pipeline import project_root
from ..services.billing import create_invoice, is_settled
from ..workers.queue import enqueue_job

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


@router.get("")
def list_jobs(status: str | None = None, project_id: int | None = None, job_type: str | None = None,
              limit: int = Query(100, le=500), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    q = db.query(RepairJob).filter(RepairJob.owner_id == user.id)
    if status:
        q = q.filter(RepairJob.status.in_(status.split(",")))
    if project_id:
        q = q.filter(RepairJob.project_id == project_id)
    if job_type:
        q = q.filter(RepairJob.job_type == job_type)
    return [job_summary(j) for j in q.order_by(RepairJob.created_at.desc()).limit(limit).all()]


@router.get("/{job_id}")
def get_job(job_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return job_detail(get_owned_job(job_id, user, db))


@router.get("/{job_id}/status")
def get_job_status(job_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Lightweight polling endpoint used by the live tracker."""
    j = get_owned_job(job_id, user, db)
    return {"id": j.id, "status": j.status, "progress": j.progress, "event_count": len(j.events),
            "updated_at": j.updated_at.isoformat() if j.updated_at else None}


@router.post("/{job_id}/approve")
def approve(job_id: str, body: ApproveIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    job = get_owned_job(job_id, user, db)
    if job.owner_id != user.id:
        raise HTTPException(403, "Only the customer who owns this project can approve its fixes")
    if job.status != JobStatus.WAITING_FOR_APPROVAL.value:
        raise HTTPException(409, f"Job is {job.status}; only verified fixes waiting for approval can be approved")
    if job.project.data_deleted_at:
        raise HTTPException(409, "This project's data was deleted, so this fix can no longer be delivered. "
                                 "Upload the code again and report the issue to get a new fix.")
    if not job.reports or job.reports[-1].status != "VERIFIED":
        raise HTTPException(409, "This job has no successful verification report")
    db.add(ApprovalRecord(job_id=job.id, user_id=user.id, decision="approved", feedback=body.comment))
    set_status(db, job, JobStatus.APPROVED, "Customer approved the verified fix. Production remains unchanged until "
                                            "the patch is merged by the customer.", level="success")
    audit(db, "job.approved", user.id, "job", job.id, {"comment": body.comment[:500]}, security=True)
    inv = create_invoice(db, job)
    add_event(db, job, f"Invoice {inv.number} created: {inv.currency} {inv.amount_due:,}"
                       + (f" ({inv.discount_reason})" if inv.discount_reason else "") + ".", stage="PAYMENT")
    if inv.status == "paid" and inv.payment_mode == "prepaid":
        add_event(db, job, f"Invoice {inv.number} settled with your prepaid {inv.tier} fix.", stage="PAYMENT", level="success")
        job_notify(db, job, f"Fix approved: {job.id}",
                   f"Paid with your prepaid {inv.tier} fix. The patch download and pull request are unlocked.", "success")
    else:
        job_notify(db, job, f"Fix approved: {job.id}",
                   f"Pay invoice {inv.number} ({inv.currency} {inv.amount_due:,}) to download the patch or open a pull request.", "success")
    return job_detail(job)


@router.post("/{job_id}/reject")
def reject(job_id: str, body: RejectIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    job = get_owned_job(job_id, user, db)
    if job.owner_id != user.id:
        raise HTTPException(403, "Only the project owner can reject fixes")
    if job.status != JobStatus.WAITING_FOR_APPROVAL.value:
        raise HTTPException(409, f"Job is {job.status}; it cannot be rejected now")
    db.add(ApprovalRecord(job_id=job.id, user_id=user.id, decision="rejected", feedback=body.feedback))
    set_status(db, job, JobStatus.REJECTED, "Customer rejected the fix. The original application is unchanged.",
               level="warning", details={"feedback": body.feedback})
    audit(db, "job.rejected", user.id, "job", job.id, {"feedback": body.feedback[:500]}, security=True)
    return job_detail(job)


@router.post("/{job_id}/complete")
def complete(job_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Local (no GitHub) workflow: mark an approved fix as delivered after the patch was downloaded."""
    job = get_owned_job(job_id, user, db)
    if job.status not in (JobStatus.APPROVED.value, JobStatus.PR_CREATED.value):
        raise HTTPException(409, "Only approved fixes can be marked as delivered")
    _require_payment(db, job)
    set_status(db, job, JobStatus.COMPLETED, "Fix delivered to the customer.", level="success")
    job_notify(db, job, f"Fix delivered: {job.id}", "The repair is complete.", "success")
    return job_detail(job)


@router.post("/{job_id}/retry")
def retry(job_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    job = get_owned_job(job_id, user, db)
    if job.status not in (JobStatus.FAILED.value, JobStatus.NEEDS_INVESTIGATION.value):
        raise HTTPException(409, "Only failed or investigation jobs can be retried")
    new = RepairJob(job_type=job.job_type, issue_id=job.issue_id, project_id=job.project_id, owner_id=job.owner_id)
    db.add(new)
    db.commit()
    add_event(db, new, f"Retry of {job.id} submitted.", stage="SUBMITTED")
    enqueue_job(new.id)
    return job_summary(new)


def _require_payment(db: Session, job: RepairJob):
    if not is_settled(db, job):
        raise HTTPException(402, "Payment required: pay the invoice for this verified fix to unlock delivery")


def _require_patch(job: RepairJob):
    if not job.patch_text:
        raise HTTPException(404, "This job has no patch")
    if not job.reports or job.reports[-1].status != "VERIFIED":
        raise HTTPException(409, "Patch is only available for verified fixes")


@router.get("/{job_id}/patch", response_class=PlainTextResponse)
def download_patch(job_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    job = get_owned_job(job_id, user, db)
    _require_patch(job)
    r = job.reports[-1]
    commit = (job.quality or {}).get("commit_message") or \
        f"{job.id}: {job.issue.title if job.issue else 'security dependency upgrade'}"
    subject, _, body = commit.partition("\n")
    header = (f"From: Fix Delivery <noreply@fixdelivery.dev>\nSubject: [PATCH] {subject}\n\n"
              + (body.strip() + "\n\n" if body.strip() else "")
              + f"Verification: {r.status} - {r.summary}\nSignature: {r.signature}\n"
              f"Engine: {'built-in engine (no AI service)' if job.demo_mode else job.ai_model}\n---\n")
    return PlainTextResponse(header + job.patch_text, headers={
        "Content-Disposition": f'attachment; filename="{job.id}.patch"'})


@router.get("/{job_id}/report")
def download_report(job_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    job = get_owned_job(job_id, user, db)
    if not job.reports:
        raise HTTPException(404, "No verification report yet")
    d = job_detail(job)
    for t in d["test_results"]:
        t["log"] = t["log"][-4000:]
    for c in d["code_changes"]:
        c.pop("before", None)
        c.pop("after", None)
    data = json.dumps(d, indent=2, default=str)
    return StreamingResponse(io.BytesIO(data.encode()), media_type="application/json",
                             headers={"Content-Disposition": f'attachment; filename="{job.id}-verification.json"'})


@router.get("/{job_id}/patched-project")
def download_patched_project(job_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Local ZIP-based delivery: the customer's project with the verified fix applied (built on demand)."""
    job = get_owned_job(job_id, user, db)
    _require_patch(job)
    if job.status not in (JobStatus.APPROVED.value, JobStatus.PR_CREATED.value, JobStatus.COMPLETED.value):
        raise HTTPException(409, "Approve the fix before downloading the patched project")
    _require_payment(db, job)
    if job.project.data_deleted_at:
        raise HTTPException(410, "This project's data was deleted at the customer's request")
    from ..services.vault import source_workspace

    buf = io.BytesIO()
    changed = {c.file_path: c.after_content for c in job.code_changes}
    with source_workspace(job.project) as root, zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(root.rglob("*")):
            if f.is_file() and not f.is_symlink():
                rel = f.relative_to(root).as_posix()
                if "__pycache__" in rel:
                    continue
                zf.writestr(rel, changed.get(rel, None) if rel in changed else f.read_bytes())
        zf.writestr("FIX_DELIVERY_REPORT.txt",
                    f"{job.id}\nVerification: {job.reports[-1].summary}\nSignature: {job.reports[-1].signature}\n")
    buf.seek(0)
    safe = re.sub(r"[^A-Za-z0-9_-]+", "-", job.project.name).strip("-") or "project"
    return StreamingResponse(buf, media_type="application/zip",
                             headers={"Content-Disposition": f'attachment; filename="{safe}-{job.id}-fixed.zip"'})


@router.post("/{job_id}/pull-request")
def create_pr(job_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    job = get_owned_job(job_id, user, db)
    if job.owner_id != user.id:
        raise HTTPException(403, "Only the project owner can open pull requests")
    if job.status != JobStatus.APPROVED.value:
        raise HTTPException(409, "A pull request can only be created after the fix is approved")
    _require_payment(db, job)
    p = job.project
    if not p.github_repo:
        raise HTTPException(400, "This project is not linked to a GitHub repository. Use the patch download instead.")
    conn = db.query(GitHubConnection).filter(GitHubConnection.user_id == user.id).first()
    token = decrypt_secret(conn.encrypted_token) if conn else None
    if not token:
        raise HTTPException(400, "Connect GitHub in Settings first")
    r = job.reports[-1]
    a = job.analyses[-1] if job.analyses else None
    body = (f"## Fix Delivery {job.id}\n\n**Issue:** {job.issue.title if job.issue else 'Security dependency upgrade'}\n\n"
            + (f"**Root cause:** {a.root_cause}\n\n**Explanation:** {a.explanation}\n\n" if a else "")
            + f"### Verification ({r.status})\n{r.summary}\n\n"
            + "\n".join(f"- [{'x' if c['passed'] else ' '}] {c['name']}" for c in r.checks if not c.get("info"))
            + f"\n\nModified files: {', '.join(r.modified_files)}\n\nVerification signature: `{r.signature}`\n\n"
            + ("> Generated by the built-in engine (no AI service).\n\n" if job.demo_mode else "")
            + "This PR was approved by the customer. It was not merged or deployed automatically.")
    q = job.quality or {}
    if q.get("pr_description"):
        body = (q["pr_description"] + f"\n\n## Verification checks ({r.status})\n"
                + "\n".join(f"- [{'x' if c['passed'] else ' '}] {c['name']}" for c in r.checks if not c.get("info"))
                + f"\n\nVerification signature: `{r.signature}`\n\n"
                + "This PR was approved by the customer. It was not merged or deployed automatically.")
    branch = f"fix-delivery/{job.id.lower()}"
    try:
        pr = GitHubClient(token).create_pull_request(
            p.github_repo, p.github_branch or "main", branch, {c.file_path: c.after_content for c in job.code_changes},
            title=f"[Fix Delivery] {job.issue.title[:80] if job.issue else 'Security dependency upgrade'}", body=body,
            commit_message=q.get("commit_message") or f"Fix Delivery {job.id}: verified fix")
    except GitHubError as e:
        add_event(db, job, f"Pull request creation failed: {e}", level="error")
        raise HTTPException(502, str(e))
    job.pr_url, job.pr_number, job.pr_branch, job.pr_state, job.commit_sha = pr["url"], pr["number"], branch, pr["state"], pr["commit_sha"]
    db.commit()
    set_status(db, job, JobStatus.PR_CREATED, f"Pull request #{pr['number']} opened on {p.github_repo}.", level="success",
               details=pr)
    audit(db, "github.pr_created", user.id, "job", job.id, {"repo": p.github_repo, "pr": pr["number"]}, security=True)
    job_notify(db, job, f"Pull request created for {job.id}", pr["url"], "success")
    return job_detail(job)


@router.post("/{job_id}/pull-request/refresh")
def refresh_pr(job_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    job = get_owned_job(job_id, user, db)
    if not job.pr_number:
        raise HTTPException(404, "No pull request")
    conn = db.query(GitHubConnection).filter(GitHubConnection.user_id == user.id).first()
    token = decrypt_secret(conn.encrypted_token) if conn else None
    if not token:
        raise HTTPException(400, "Connect GitHub in Settings first")
    try:
        st = GitHubClient(token).pull_request(job.project.github_repo, job.pr_number)
    except GitHubError as e:
        raise HTTPException(502, str(e))
    job.pr_state = st["state"]
    db.commit()
    if st["state"] == "merged" and job.status == JobStatus.PR_CREATED.value:
        set_status(db, job, JobStatus.COMPLETED, "Pull request merged by the customer. Fix delivered.", level="success")
    return job_detail(job)
