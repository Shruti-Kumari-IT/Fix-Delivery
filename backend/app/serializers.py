"""Convert ORM objects into API responses."""
from __future__ import annotations

from .models import (
    AIAnalysis, Issue, JobEvent, Notification, Project, RepairJob, SecurityScan, TestResult, TwinEnvironment,
    User, VerificationReport,
)


def iso(dt):
    return dt.isoformat() if dt else None


def user_out(u: User) -> dict:
    return {"id": u.id, "email": u.email, "full_name": u.full_name, "company": u.company, "role": u.role,
            "is_active": u.is_active, "email_verified": u.email_verified, "created_at": iso(u.created_at), "last_login_at": iso(u.last_login_at),
            "phone": u.phone, "notify_sms": bool(u.notify_sms), "notify_whatsapp": bool(u.notify_whatsapp),
            "whatsapp_free_ready": bool(getattr(u, "callmebot_apikey", None))}


def project_out(p: Project, extra: dict | None = None) -> dict:
    d = {"id": p.id, "name": p.name, "description": p.description, "language": p.language, "framework": p.framework,
         "source_type": p.source_type, "github_repo": p.github_repo, "github_branch": p.github_branch,
         "is_demo": p.is_demo, "file_count": p.file_count, "total_lines": p.total_lines,
         "nightly_patch_enabled": p.nightly_patch_enabled, "nightly_patch_hour": p.nightly_patch_hour,
         "last_patch_run_at": iso(p.last_patch_run_at), "created_at": iso(p.created_at), "owner_id": p.owner_id,
         "has_source": bool(p.storage_path), "retention_policy": p.retention_policy or "keep",
         "encrypted_at_rest": bool(p.data_key_wrapped), "data_deleted_at": iso(p.data_deleted_at)}
    if extra:
        d.update(extra)
    return d


def issue_out(i: Issue) -> dict:
    return {"id": i.id, "project_id": i.project_id, "title": i.title, "description": i.description,
            "error_log": i.error_log, "repro_test": i.repro_test or "", "severity": i.severity, "category": i.category, "tier": i.tier,
            "attachments": [{k: a[k] for k in ("name", "size", "kind") if k in a} for a in (i.attachments or [])],
            "created_at": iso(i.created_at)}


def job_summary(j: RepairJob) -> dict:
    return {"id": j.id, "job_type": j.job_type, "status": j.status, "progress": j.progress,
            "project_id": j.project_id, "project_name": j.project.name if j.project else None,
            "issue_id": j.issue_id, "title": j.issue.title if j.issue else "Nightly security patch check",
            "severity": j.issue.severity if j.issue else "medium", "category": j.issue.category if j.issue else "dependency",
            "ai_provider": j.ai_provider, "demo_mode": j.demo_mode, "runner": j.runner,
            "created_at": iso(j.created_at), "updated_at": iso(j.updated_at), "finished_at": iso(j.finished_at),
            "duration_seconds": j.duration_seconds, "pr_url": j.pr_url, "owner_id": j.owner_id}


def event_out(e: JobEvent) -> dict:
    return {"id": e.id, "status": e.status, "stage": e.stage, "level": e.level, "message": e.message,
            "details": e.details, "created_at": iso(e.created_at)}


def analysis_out(a: AIAnalysis) -> dict:
    return {"provider": a.provider, "model": a.model, "is_mock": a.is_mock, "error_summary": a.error_summary,
            "root_cause": a.root_cause, "explanation": a.explanation, "affected_files": a.affected_files,
            "affected_functions": a.affected_functions, "proposed_solution": a.proposed_solution,
            "potential_risks": a.potential_risks, "recommended_tests": a.recommended_tests,
            "complexity": a.complexity, "confidence": a.confidence, "verified_by_tests": a.verified_by_tests,
            "created_at": iso(a.created_at)}


def test_out(t: TestResult) -> dict:
    return {"id": t.id, "phase": t.phase, "suite": t.suite, "outcome": t.outcome, "total": t.total,
            "passed": t.passed, "failed": t.failed, "errors": t.errors, "duration_seconds": t.duration_seconds,
            "exit_code": t.exit_code, "tests": t.tests, "log": t.log, "executed": t.executed,
            "created_at": iso(t.created_at)}


def twin_out(t: TwinEnvironment) -> dict:
    return {"twin_id": t.twin_id, "job_id": t.job_id, "runner": t.runner, "image": t.image, "status": t.status,
            "cpu_limit": t.cpu_limit, "memory_limit": t.memory_limit, "network": t.network,
            "timeout_seconds": t.timeout_seconds, "files_copied": t.files_copied, "files_excluded": t.files_excluded,
            "mocks": t.mocks, "synthetic_env_keys": t.synthetic_env_keys, "created_at": iso(t.created_at),
            "expires_at": iso(t.expires_at), "destroyed_at": iso(t.destroyed_at), "deletion_record": t.deletion_record}


def report_out(r: VerificationReport) -> dict:
    return {"id": r.id, "status": r.status, "summary": r.summary, "checks": r.checks, "repro_before": r.repro_before,
            "repro_after": r.repro_after, "regression_before": r.regression_before,
            "regression_after": r.regression_after, "modified_files": r.modified_files,
            "reproduction_test": r.reproduction_test, "signature": r.signature, "created_at": iso(r.created_at)}


def scan_out(s: SecurityScan, full: bool = True) -> dict:
    d = {"id": s.id, "project_id": s.project_id, "project_name": s.project.name if s.project else None,
         "job_id": s.job_id, "scan_type": s.scan_type, "status": s.status, "risk_level": s.risk_level,
         "counts": s.counts, "tools_run": s.tools_run, "tools_unavailable": s.tools_unavailable,
         "recommended_upgrades": s.recommended_upgrades, "created_at": iso(s.created_at)}
    if full:
        d["findings"] = s.findings
    return d


def notification_out(n: Notification) -> dict:
    return {"id": n.id, "kind": n.kind, "title": n.title, "message": n.message, "link": n.link, "read": n.read,
            "created_at": iso(n.created_at)}


def job_detail(j: RepairJob) -> dict:
    d = job_summary(j)
    d.update({
        "issue": issue_out(j.issue) if j.issue else None,
        "ai_model": j.ai_model,
        "error_message": j.error_message,
        "investigation_notes": j.investigation_notes,
        "security_warnings": j.security_warnings or [],
        "injection_findings": j.injection_findings or [],
        "localization": j.localization,
        "repair_search": j.repair_search,
        "quality": j.quality,
        "pr_number": j.pr_number, "pr_branch": j.pr_branch, "pr_state": j.pr_state, "commit_sha": j.commit_sha,
        "started_at": iso(j.started_at),
        "events": [event_out(e) for e in j.events],
        "analysis": analysis_out(j.analyses[-1]) if j.analyses else None,
        "twin": twin_out(j.twins[-1]) if j.twins else None,
        "code_changes": [{"file_path": c.file_path, "diff": c.diff, "before": c.before_content, "after": c.after_content,
                          "lines_added": c.lines_added, "lines_removed": c.lines_removed} for c in j.code_changes],
        "test_results": [test_out(t) for t in j.test_results],
        "report": report_out(j.reports[-1]) if j.reports else None,
        "approvals": [{"decision": a.decision, "feedback": a.feedback, "created_at": iso(a.created_at)} for a in j.approvals],
        "has_patch": bool(j.patch_text),
    })
    from sqlalchemy.orm import object_session

    from .models import Invoice
    from .services.billing import delivery_window, invoice_out  # local import avoids a cycle

    w = delivery_window(j)
    d["delivery"] = {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in w.items()}
    sess = object_session(j)
    d["invoice"] = invoice_out(sess.query(Invoice).filter(Invoice.job_id == j.id).first()) if sess else None
    return d
