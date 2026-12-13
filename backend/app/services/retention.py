"""Customer data retention: automatic and on-demand deletion with a signed deletion certificate.

What is erased for a project:
  * the encrypted code archive and any plain source folder (overwritten, then removed)
  * the project's encryption key (crypto-shredding: leftover copies become unreadable)
  * uploaded attachments and any remaining Error Twin folders
  * every database field that holds the customer's code, logs, patch or test output
What is kept (needed for tax and accounting, contains no customer code):
  * job numbers, dates, status, prices, invoices, and the signed pass/fail verification result
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import (ACTIVE_STATUSES, AIAnalysis, ApprovalRecord, CodeChange, DeletionCertificate, Invoice, Issue, JobEvent, Project,
                      Notification, RepairJob, SecurityScan, TestResult, TwinEnvironment, User,
                      VerificationReport)
from ..security import sign_record
from .vault import destroy_key, shred_tree, vault_file

log = logging.getLogger("fixdelivery.retention")
settings = get_settings()

POLICIES = {
    "keep": "Keep until I delete it",
    "after_delivery": "Delete automatically after the fix is delivered",
    "24h": "Delete automatically 24 hours after the last job",
    "7d": "Delete automatically 7 days after the last job",
}
ACTIVE = {s.value for s in ACTIVE_STATUSES}
DELIVERED = {"APPROVED", "PR_CREATED", "COMPLETED"}
REDACTED = "[deleted at customer's request]"


def _aware(d: datetime | None) -> datetime | None:
    return d.replace(tzinfo=timezone.utc) if d and d.tzinfo is None else d


def has_active_jobs(db: Session, p: Project) -> bool:
    return db.query(RepairJob).filter(RepairJob.project_id == p.id, RepairJob.status.in_(ACTIVE)).count() > 0


def _has_data(db: Session, p: Project) -> bool:
    return bool(p.storage_path or p.data_key_wrapped or vault_file(p.id).exists()
                or db.query(RepairJob).filter(RepairJob.project_id == p.id).count())


def deletion_due_at(db: Session, p: Project) -> datetime | None:
    """When the project's retention policy says its data must be erased (None = not scheduled)."""
    if p.data_deleted_at or p.retention_policy == "keep":
        return None
    jobs = db.query(RepairJob).filter(RepairJob.project_id == p.id).all()
    if p.retention_policy == "after_delivery":
        delivered = []
        for j in jobs:
            if j.status not in DELIVERED:
                continue
            inv = db.query(Invoice).filter(Invoice.job_id == j.id).first()
            if not inv or inv.status not in ("paid", "waived"):
                continue  # not delivered until it is paid for
            appr = db.query(ApprovalRecord).filter(ApprovalRecord.job_id == j.id,
                                                   ApprovalRecord.decision == "approved").order_by(ApprovalRecord.id.desc()).first()
            times = [t for t in (_aware(inv.paid_at), _aware(appr.created_at) if appr else None) if t]
            delivered.append(max(times) if times else _aware(j.updated_at))
        if not delivered:
            return None
        return max(delivered) + timedelta(minutes=settings.retention_grace_minutes)
    period = {"24h": timedelta(hours=24), "7d": timedelta(days=7)}.get(p.retention_policy)
    if not period:
        return None
    times = [_aware(p.created_at)] + [_aware(j.finished_at or j.updated_at or j.created_at) for j in jobs]
    return max(t for t in times if t) + period


def _redact_job(db: Session, job: RepairJob, counts: dict) -> None:
    job.patch_text = None
    job.localization = None
    job.repair_search = None
    job.quality = None
    job.injection_findings = []
    job.security_warnings = []
    job.error_message = REDACTED if job.error_message else None
    job.investigation_notes = None
    for c in db.query(CodeChange).filter(CodeChange.job_id == job.id).all():
        c.diff, c.before_content, c.after_content, c.file_path = "", "", "", REDACTED
        counts["code_changes"] += 1
    for t in db.query(TestResult).filter(TestResult.job_id == job.id).all():
        t.log, t.tests = "", []
        counts["test_logs"] += 1
    for a in db.query(AIAnalysis).filter(AIAnalysis.job_id == job.id).all():
        a.error_summary = a.root_cause = a.explanation = a.proposed_solution = REDACTED
        a.affected_files, a.affected_functions, a.potential_risks, a.recommended_tests, a.raw = [], [], [], [], {}
        counts["ai_analyses"] += 1
    for r in db.query(VerificationReport).filter(VerificationReport.job_id == job.id).all():
        r.reproduction_test, r.modified_files = "", []  # status, summary and signature stay as proof
        counts["reports_redacted"] += 1
    for tw in db.query(TwinEnvironment).filter(TwinEnvironment.job_id == job.id).all():
        if tw.workspace_path:
            res = shred_tree(Path(tw.workspace_path).parent)
            counts["files_shredded"] += res["files"]
            counts["bytes_shredded"] += res["bytes"]
        tw.workspace_path, tw.files_excluded, tw.mocks, tw.synthetic_env_keys = "", [], [], []
    for n in db.query(Notification).filter(Notification.link.like(f"%{job.id}%")).all():
        n.message = "Details removed: this project's data was deleted."
        counts["notifications_redacted"] += 1
    events = db.query(JobEvent).filter(JobEvent.job_id == job.id).all()
    counts["events_removed"] += len(events)
    for e in events:
        db.delete(e)
    db.add(JobEvent(job_id=job.id, status=job.status, stage="DATA_DELETED", level="info",
                    message="All code, logs, test output and patches for this job were deleted at the customer's "
                            "request. The signed verification result and the invoice are kept.", details={}))


def purge_project_data(db: Session, p: Project, reason: str = "manual", actor: User | None = None) -> DeletionCertificate:
    """Erase everything the customer gave us for this project and return a signed certificate."""
    now = datetime.now(timezone.utc)
    counts = {"files_shredded": 0, "bytes_shredded": 0, "attachments": 0, "code_changes": 0, "test_logs": 0,
              "ai_analyses": 0, "reports_redacted": 0, "events_removed": 0, "issues_redacted": 0,
              "security_scans_redacted": 0, "jobs": 0, "notifications_redacted": 0}
    base = Path(settings.storage_dir) / "projects" / str(p.id)
    res = shred_tree(base)
    counts["files_shredded"] += res["files"]
    counts["bytes_shredded"] += res["bytes"]
    if p.storage_path and Path(p.storage_path).exists() and not p.is_demo:
        res = shred_tree(Path(p.storage_path))
        counts["files_shredded"] += res["files"]
        counts["bytes_shredded"] += res["bytes"]
    for issue in db.query(Issue).filter(Issue.project_id == p.id).all():
        adir = Path(settings.storage_dir) / "attachments" / str(issue.id)
        res = shred_tree(adir)
        counts["attachments"] += res["files"]
        counts["bytes_shredded"] += res["bytes"]
        issue.title = f"Issue #{issue.id} (data deleted)"
        issue.description, issue.error_log, issue.attachments = "", "", []
        issue.repro_test = ""
        counts["issues_redacted"] += 1
    for job in db.query(RepairJob).filter(RepairJob.project_id == p.id).all():
        _redact_job(db, job, counts)
        counts["jobs"] += 1
    for sc in db.query(SecurityScan).filter(SecurityScan.project_id == p.id).all():
        sc.findings, sc.recommended_upgrades = [], []
        counts["security_scans_redacted"] += 1
    from ..models import BugScan

    for bs in db.query(BugScan).filter(BugScan.project_id == p.id).all():
        bs.findings, bs.summary = [], {"redacted": True}
        counts["security_scans_redacted"] += 1
    key_destroyed = destroy_key(p)
    p.storage_path = None
    p.data_deleted_at = now
    p.nightly_patch_enabled = False

    owner = db.get(User, p.owner_id)
    seq = db.query(DeletionCertificate).count() + 1
    number = f"FDD-{now:%Y%m}-{seq:05d}"
    items = {**counts, "encryption_key_destroyed": key_destroyed,
             "kept": ["job numbers and dates", "prices and invoices", "signed pass/fail verification result"],
             "method": "Files overwritten with random data, then removed; per-project AES key destroyed; "
                       "code, logs, patches and test output cleared from the database"}
    record = {"certificate": number, "project_id": p.id, "project_name": p.name, "owner": owner.email if owner else "",
              "reason": reason, "deleted_at": now.isoformat(), "items": items,
              "requested_by": actor.email if actor else "automatic retention policy"}
    cert = DeletionCertificate(number=number, project_id=p.id, owner_id=p.owner_id, project_name=p.name, reason=reason,
                               items={**items, "requested_by": record["requested_by"], "deleted_at": record["deleted_at"],
                                      "owner_email": record["owner"]},
                               key_destroyed=key_destroyed, signature=sign_record(record), created_at=now)
    db.add(cert)
    db.commit()
    db.refresh(cert)
    log.info("data deleted for project %s (%s): %s", p.id, reason, number)
    _email_certificate(db, cert)
    return cert


def certificate_record(cert: DeletionCertificate) -> dict:
    """The exact record that was signed, rebuilt from the stored certificate."""
    meta = ("requested_by", "deleted_at", "owner_email")
    items = {k: v for k, v in (cert.items or {}).items() if k not in meta}
    owner_email = (cert.items or {}).get("owner_email", "")
    return {"certificate": cert.number, "project_id": cert.project_id, "project_name": cert.project_name,
            "owner": owner_email, "reason": cert.reason, "deleted_at": (cert.items or {}).get("deleted_at"),
            "items": items, "requested_by": (cert.items or {}).get("requested_by")}


def certificate_out(cert: DeletionCertificate | None) -> dict | None:
    if not cert:
        return None
    return {"number": cert.number, "project_name": cert.project_name, "reason": cert.reason,
            "deleted_at": (cert.items or {}).get("deleted_at"), "requested_by": (cert.items or {}).get("requested_by"),
            "key_destroyed": cert.key_destroyed, "items": {k: v for k, v in (cert.items or {}).items()
                                                           if k not in ("requested_by", "deleted_at", "owner_email")},
            "signature": cert.signature}


def certificate_pdf(db: Session, cert: DeletionCertificate) -> bytes:
    from fpdf import FPDF

    from .receipts import NAVY, _t

    owner = db.get(User, cert.owner_id)
    it = cert.items or {}
    pdf = FPDF(format="A4")
    pdf.set_auto_page_break(True, 18)
    pdf.add_page()
    pdf.set_fill_color(*NAVY)
    pdf.rect(0, 0, 210, 34, "F")
    pdf.set_xy(14, 10)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 20)
    pdf.cell(0, 9, _t(settings.business_name))
    pdf.set_xy(14, 20)
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(0, 5, _t("Verified software repair, delivered with proof"))
    pdf.set_xy(100, 10)
    pdf.set_font("Helvetica", "B", 14)
    pdf.cell(96, 8, _t("Certificate of Data Deletion"), align="R")
    pdf.set_xy(100, 19)
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(96, 5, _t(f"No. {cert.number}"), align="R")

    pdf.set_text_color(15, 23, 42)
    pdf.set_xy(14, 44)
    pdf.set_font("Helvetica", "", 10.5)
    deleted = it.get("deleted_at", "")[:19].replace("T", " ")
    pdf.multi_cell(182, 6, _t(
        f"This certifies that all source code and related data supplied for the project \"{cert.project_name}\" "
        f"by {owner.email if owner else 'the customer'} were permanently deleted from the {settings.business_name} "
        f"server on {deleted} UTC."))
    pdf.ln(3)
    rows = [
        ("Reason", {"manual": "Deleted on the customer's request", "after_delivery": "Automatic: after delivery",
                    "24h": "Automatic: 24 hours after last job", "7d": "Automatic: 7 days after last job",
                    "project_deleted": "Project deleted by the customer"}.get(cert.reason, cert.reason)),
        ("Requested by", str(it.get("requested_by", ""))),
        ("Files overwritten and removed", f"{it.get('files_shredded', 0)} ({it.get('bytes_shredded', 0):,} bytes)"),
        ("Attachments removed", str(it.get("attachments", 0))),
        ("Encryption key destroyed", "Yes" if cert.key_destroyed else "No key existed (unencrypted demo data)"),
        ("Repair jobs cleared", str(it.get("jobs", 0))),
        ("Code changes cleared", str(it.get("code_changes", 0))),
        ("Test logs cleared", str(it.get("test_logs", 0))),
        ("AI analyses cleared", str(it.get("ai_analyses", 0))),
        ("Security scan findings cleared", str(it.get("security_scans_redacted", 0))),
    ]
    for k, v in rows:
        pdf.set_font("Helvetica", "B", 9.5)
        pdf.cell(70, 7, _t(k), border="B")
        pdf.set_font("Helvetica", "", 9.5)
        pdf.cell(112, 7, _t(v), border="B", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(0, 6, "Method", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9.5)
    pdf.multi_cell(182, 5, _t(str(it.get("method", ""))))
    pdf.ln(2)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(0, 6, "Retained (contains no customer code)", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9.5)
    pdf.multi_cell(182, 5, _t(", ".join(it.get("kept", []))))
    pdf.ln(4)
    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(0, 5, "Digital signature (HMAC-SHA256)", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Courier", "", 8.5)
    pdf.multi_cell(182, 4.5, cert.signature)
    pdf.ln(2)
    pdf.set_font("Helvetica", "I", 8)
    pdf.set_text_color(90, 100, 115)
    pdf.multi_cell(182, 4.2, _t(
        "Note: on solid-state drives the hardware may keep old blocks internally, so overwriting is best effort. "
        "Uploaded code was stored only in encrypted form, and its key has been destroyed, so any such remnant "
        "cannot be decrypted."))
    return bytes(pdf.output())


def _email_certificate(db: Session, cert: DeletionCertificate) -> None:
    try:
        from . import email as mailer

        user = db.get(User, cert.owner_id)
        mailer.send(user.email, f"[Fix Delivery] Data deletion certificate {cert.number}",
                    "Your project data has been deleted",
                    [f"All code and data for \"{cert.project_name}\" were permanently deleted from our server.",
                     "Your signed certificate of deletion is attached as a PDF."],
                    button=("Open projects", f"{settings.app_base_url.rstrip('/')}/app/projects"),
                    attachments=[(f"{cert.number}.pdf", certificate_pdf(db, cert), "application/pdf")])
    except Exception:  # an email problem must never undo a deletion
        log.exception("Could not email deletion certificate %s", cert.number)


def sweep_retention(db: Session, now: datetime | None = None) -> list[str]:
    """Delete the data of every project whose retention period has ended. Returns certificate numbers."""
    now = now or datetime.now(timezone.utc)
    done = []
    for p in db.query(Project).filter(Project.data_deleted_at.is_(None), Project.retention_policy != "keep").all():
        due = deletion_due_at(db, p)
        if not due or due > now or has_active_jobs(db, p) or not _has_data(db, p):
            continue
        try:
            done.append(purge_project_data(db, p, reason=p.retention_policy).number)
        except Exception:
            db.rollback()
            log.exception("retention sweep failed for project %s", p.id)
    return done
