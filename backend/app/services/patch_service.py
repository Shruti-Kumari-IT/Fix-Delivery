"""Security scans and the nightly security patch service.

A patch job upgrades vulnerable pinned dependencies inside an Error Twin:
  ANALYZING (scan) -> TWIN_CREATED -> REPRODUCING (install current pins, version-check test fails)
  -> FIX_GENERATED (requirements.txt rewritten) -> TESTING (install upgrades, version test + regression)
  -> VERIFIED -> WAITING_FOR_APPROVAL.
Production dependencies are never upgraded automatically.
"""
from __future__ import annotations

from pathlib import Path

import re
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from ..models import CodeChange, JobStatus, Project, RepairJob, SecurityScan, TwinEnvironment
from .events import audit, notify
from .jobs import add_event, job_notify, set_status
from .pipeline import _destroy_twin, _build_report, _fail, _needs_investigation, _store_test, _twin_row, evaluate, project_root
from .security.scanner import scan_project
from .twin.engine import Twin, create_twin
from .twin.fix_guard import validate_and_apply
from .ai.base import Edit
from .twin.runners import RunnerUnavailable, select_runner

VERSION_TEST = "test_fd_dependency_versions.py"


def run_security_scan(db: Session, project: Project, scan_type: str = "project", job_id: str | None = None) -> SecurityScan:
    from .vault import source_workspace

    with source_workspace(project) as root:
        return _run_security_scan(db, project, root, scan_type, job_id)


def _run_security_scan(db: Session, project: Project, root: Path, scan_type: str, job_id: str | None) -> SecurityScan:
    result = scan_project(root) if root.exists() else {
        "findings": [], "counts": {"total": 0}, "risk_level": "unknown", "tools_run": [],
        "tools_unavailable": [{"tool": "all", "reason": "project has no source code"}], "recommended_upgrades": []}
    scan = SecurityScan(project_id=project.id, owner_id=project.owner_id, job_id=job_id, scan_type=scan_type,
                        status="completed", risk_level=result["risk_level"], tools_run=result["tools_run"],
                        tools_unavailable=result["tools_unavailable"], findings=result["findings"],
                        counts=result["counts"], recommended_upgrades=result["recommended_upgrades"])
    db.add(scan)
    db.commit()
    audit(db, "security.scan", project.owner_id, "project", project.id,
          {"scan_id": scan.id, "type": scan_type, "risk": scan.risk_level, "findings": result["counts"].get("total", 0)},
          security=True)
    return scan


def _version_test(upgrades: list[dict]) -> str:
    checks = "\n".join(
        f'    ("{u["package"]}", "{u["target"]}"),' for u in upgrades
    )
    return f'''"""Fix Delivery dependency verification: installed versions must include the security fixes."""
from importlib.metadata import version

import pytest

REQUIRED = [
{checks}
]


def _v(s):
    out = []
    for part in s.split(".")[:4]:
        digits = "".join(ch for ch in part if ch.isdigit())
        out.append(int(digits or 0))
    return tuple(out + [0] * (4 - len(out)))


@pytest.mark.parametrize("package,minimum", REQUIRED)
def test_fd_security_fix_installed(package, minimum):
    assert _v(version(package)) >= _v(minimum), f"{{package}} {{version(package)}} < {{minimum}}"
'''


def _rewrite_requirements(text: str, upgrades: list[dict]) -> str:
    out = text
    for u in upgrades:
        out = re.sub(rf"(?im)^(\s*{re.escape(u['package'])}\s*(\[[^\]]*\])?\s*)==\s*[0-9][0-9A-Za-z.\-]*",
                     rf"\g<1>=={u['target']}", out)
    return out


def run_patch_job(db: Session, job: RepairJob) -> None:
    from .vault import source_workspace

    with source_workspace(job.project) as root:
        _run_patch_job(db, job, root)


def _run_patch_job(db: Session, job: RepairJob, root: Path) -> None:
    project = job.project
    job.ai_provider = "none"
    job.ai_model = "deterministic-upgrade-engine"
    db.commit()
    set_status(db, job, JobStatus.ANALYZING, "Scanning dependencies for known vulnerabilities and available security updates.")
    scan = run_security_scan(db, project, "nightly", job_id=job.id)
    upgrades = [u for u in scan.recommended_upgrades if u["file"] == "requirements.txt"]
    if not upgrades:
        set_status(db, job, JobStatus.COMPLETED,
                   f"Scan complete: no vulnerable pinned dependencies with available fixes "
                   f"({scan.counts.get('total', 0)} other findings in scan #{scan.id}).", level="success")
        job_notify(db, job, f"Security check clean for {project.name}", "No dependency upgrades are needed.", "success")
        return
    add_event(db, job, f"{len(upgrades)} vulnerable package(s) with security fixes available.", stage="ANALYZING",
              details={"upgrades": upgrades, "scan_id": scan.id})

    twin: Twin | None = None
    twin_row: TwinEnvironment | None = None
    try:
        try:
            runner = select_runner(project.is_demo, "")
        except RunnerUnavailable as e:
            _fail(db, job, str(e))
            return
        job.runner = runner.name
        twin = create_twin(root, runner)
        twin_row = _twin_row(db, job, twin)
        set_status(db, job, JobStatus.TWIN_CREATED, f"Error Twin {twin.twin_id} created for upgrade testing ({runner.isolation}).",
                   level="success", details={"twin_id": twin.twin_id, "mocks": twin.mocks})

        current_specs = [f"{u['package']}=={u['current']}" for u in upgrades]
        target_specs = [f"{u['package']}=={u['target']}" for u in upgrades]
        no_deps = runner.name == "local"  # local sandbox overlays only the packages under test

        set_status(db, job, JobStatus.REPRODUCING, "Installing the currently pinned (vulnerable) versions in the twin.")
        res = twin.install_packages(current_specs, no_deps=no_deps)
        if res.exit_code != 0:
            _needs_investigation(db, job, "Could not install the current dependency versions inside the twin "
                                          "(package index unreachable or no compatible wheels).",
                                 "Check network access to PyPI for the twin installer. Log: " + res.stdout[-600:])
            return
        test_rel = f"{twin.test_dir}/{VERSION_TEST}" if twin.test_dir else VERSION_TEST
        (twin.workspace / test_rel).write_text(_version_test(upgrades), encoding="utf-8")
        vt_before = twin.run_pytest([test_rel], label="versions-before")
        _store_test(db, job, "before", "reproduction", vt_before)
        reg_targets = [twin.test_dir] if twin.test_dir else ["."]
        reg_before = twin.run_pytest(reg_targets, ignore=[test_rel, "_fd_twin", ".deps"], label="regression-before")
        _store_test(db, job, "before", "regression", reg_before)
        if vt_before.outcome == "passed":
            _needs_investigation(db, job, "The vulnerable versions could not be confirmed inside the twin.",
                                 "Verify requirements.txt matches what is deployed.")
            return
        add_event(db, job, "Confirmed: vulnerable versions are installed (version check fails).", level="success",
                  stage="REPRODUCING")

        req = twin.workspace / "requirements.txt"
        before_text = req.read_text(encoding="utf-8")
        after_text = _rewrite_requirements(before_text, upgrades)
        changes = validate_and_apply(twin.workspace, [Edit("requirements.txt", before_text, after_text)],
                                     allow_dependency_files=True)
        db.query(CodeChange).filter(CodeChange.job_id == job.id).delete()
        for ch in changes:
            db.add(CodeChange(job_id=job.id, file_path=ch.path, diff=ch.diff, before_content=ch.before,
                              after_content=ch.after, lines_added=ch.added, lines_removed=ch.removed))
        job.patch_text = "".join(ch.diff for ch in changes)
        db.commit()
        set_status(db, job, JobStatus.FIX_GENERATED, "Upgrade patch generated: " + ", ".join(
            f"{u['package']} {u['current']} -> {u['target']}" for u in upgrades), level="success")

        set_status(db, job, JobStatus.TESTING, "Installing upgraded versions and running the test suite.")
        res = twin.install_packages(target_specs, no_deps=no_deps)
        if res.exit_code != 0:
            _fail(db, job, "Upgraded packages could not be installed in the twin: " + res.stdout[-800:])
            return
        vt_after = twin.run_pytest([test_rel], label="versions-after")
        _store_test(db, job, "after", "reproduction", vt_after)
        reg_after = twin.run_pytest(reg_targets, ignore=[test_rel, "_fd_twin", ".deps"], label="regression-after")
        _store_test(db, job, "after", "regression", reg_after)
        verdict = evaluate(vt_before, vt_after, reg_before, reg_after)
        report = _build_report(job, verdict, vt_before, vt_after, reg_before, reg_after, changes,
                               _version_test(upgrades), twin)
        db.add(report)
        db.commit()
        if not verdict["verified"]:
            _fail(db, job, "Upgrade did not pass verification: " + verdict["summary"])
            return
        _destroy_twin(db, job, twin, twin_row)
        set_status(db, job, JobStatus.VERIFIED, "Upgrade verified: " + verdict["summary"], level="success",
                   details={"checks": verdict["checks"]})
        set_status(db, job, JobStatus.WAITING_FOR_APPROVAL, "Security upgrade waiting for customer approval.")
        job_notify(db, job, f"Security patch ready for {project.name}",
                   f"{len(upgrades)} upgrade(s) verified in an Error Twin. Approval required.", "warning")
    finally:
        _destroy_twin(db, job, twin, twin_row)


def create_patch_job(db: Session, project: Project, trigger: str = "manual") -> RepairJob:
    job = RepairJob(job_type="security_patch", project_id=project.id, owner_id=project.owner_id)
    db.add(job)
    db.commit()
    add_event(db, job, f"Security patch check submitted ({trigger}).", stage="SUBMITTED")
    project.last_patch_run_at = datetime.now(timezone.utc)
    db.commit()
    return job
