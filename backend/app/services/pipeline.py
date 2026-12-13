"""The Fix Delivery repair pipeline.

SUBMITTED -> ANALYZING -> TWIN_CREATED -> REPRODUCING -> FIX_GENERATED -> TESTING -> VERIFIED
          -> WAITING_FOR_APPROVAL   (or NEEDS_INVESTIGATION / FAILED at any stage)

Every status reflects work that really happened: a job is only VERIFIED when the reproduction test was
executed and failed before the fix, executed and passed after it, and no regression test that passed
before the fix fails after it.
"""
from __future__ import annotations

import logging
import traceback
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import SessionLocal
from ..models import (
    AIAnalysis, AIUsage, CodeChange, JobStatus, Project, RepairJob, SecurityScan, TestResult,
    TwinEnvironment, VerificationReport,
)
from ..security import sign_record
from .ai.base import Analysis, AIProvider, FixProposal, ProviderError, ReproTest, get_provider
from .ai.context import build_context
from .events import audit
from .jobs import add_event, job_notify, set_status
from .security.injection import scan_text
from .security.scanner import scan_patch, scan_project
from .storage import project_dir
from .twin.engine import PytestRun, Twin, create_twin
from .twin.fix_guard import FixRejected, revert, validate_and_apply, validate_repro_test, unified_diff
from .twin.runners import RunnerUnavailable, select_runner

log = logging.getLogger("fixdelivery.pipeline")
settings = get_settings()
REPRO_FILENAME = "test_fd_reproduction.py"


def project_root(project: Project) -> Path:
    return Path(project.storage_path) if project.storage_path else project_dir(project.id)


# ------------------------------------------------------------------------------------------ records
def _record_usage(db: Session, job: RepairJob, provider: AIProvider, purpose: str, usage, success: bool = True):
    db.add(AIUsage(user_id=job.owner_id, job_id=job.id, provider=provider.name, model=provider.model,
                   purpose=purpose, is_mock=provider.is_mock, input_tokens=getattr(usage, "input_tokens", 0),
                   output_tokens=getattr(usage, "output_tokens", 0), success=success))


def _store_test(db: Session, job: RepairJob, phase: str, suite: str, run: PytestRun) -> TestResult:
    tr = TestResult(job_id=job.id, phase=phase, suite=suite, outcome=run.outcome, total=run.total,
                    passed=run.passed, failed=run.failed, errors=run.errors, duration_seconds=run.duration,
                    exit_code=run.exit_code, tests=run.tests, log=run.log, executed=run.executed)
    db.add(tr)
    db.commit()
    return tr


def _twin_row(db: Session, job: RepairJob, twin: Twin) -> TwinEnvironment:
    row = TwinEnvironment(
        twin_id=twin.twin_id, job_id=job.id, runner=twin.runner.name,
        image=settings.twin_image if twin.runner.name == "docker" else "host-python (restricted)",
        status="ready", workspace_path=str(twin.workspace),
        cpu_limit=settings.twin_cpu_limit if twin.runner.name == "docker" else "rlimit",
        memory_limit=settings.twin_memory_limit if twin.runner.name == "docker" else "1536m (rlimit)",
        network="none" if twin.runner.name == "docker" else "blocked (socket guard)",
        timeout_seconds=settings.twin_timeout_seconds, files_copied=twin.files_copied,
        files_excluded=twin.files_excluded[:50], mocks=twin.mocks,
        synthetic_env_keys=sorted(twin.synthetic_env), expires_at=twin.expires_at,
    )
    db.add(row)
    db.commit()
    return row


def _destroy_twin(db: Session, job: RepairJob, twin: Twin | None, row: TwinEnvironment | None) -> None:
    if not twin or getattr(twin, "_destroyed", False):
        return
    twin._destroyed = True
    try:
        record = twin.destroy(job.id)
    except Exception as e:  # pragma: no cover - best effort, reaper retries
        log.exception("twin destroy failed")
        record = {"error": str(e)}
    if row:
        row.status = "destroyed" if record.get("workspace_removed") else "failed"
        row.destroyed_at = datetime.now(timezone.utc)
        row.deletion_record = record
    add_event(db, job, f"Error Twin {twin.twin_id} destroyed; signed deletion record stored.", stage="TWIN_DESTROYED",
              details={"deletion_record": record}, commit=False)
    audit(db, "twin.destroyed", job.owner_id, "twin", twin.twin_id, record, security=True, commit=False)
    db.commit()


def _needs_investigation(db: Session, job: RepairJob, reason: str, ask: str) -> None:
    job.investigation_notes = f"{reason}\n\nWhat would help: {ask}"
    set_status(db, job, JobStatus.NEEDS_INVESTIGATION, f"Needs investigation: {reason}", level="warning",
               details={"reason": reason, "request": ask})
    job_notify(db, job, f"{job.id} needs human review",
               f"{reason} The issue was NOT fixed. {ask}", kind="warning")


def _fail(db: Session, job: RepairJob, reason: str) -> None:
    job.error_message = reason
    set_status(db, job, JobStatus.FAILED, f"Repair failed: {reason}", level="error")
    job_notify(db, job, f"{job.id} repair failed", reason, kind="error")


# ------------------------------------------------------------------------------------------ entry
def run_job(job_id: str) -> None:
    db = SessionLocal()
    try:
        job = db.get(RepairJob, job_id)
        if not job:
            return
        if job.job_type == "security_patch":
            from .patch_service import run_patch_job

            run_patch_job(db, job)
        else:
            run_repair_job(db, job)
    except Exception as e:  # never leave a job silently stuck
        log.exception("job %s crashed", job_id)
        db.rollback()
        job = db.get(RepairJob, job_id)
        if job and job.status not in {s.value for s in (JobStatus.FAILED, JobStatus.NEEDS_INVESTIGATION, JobStatus.COMPLETED,
                                                         JobStatus.WAITING_FOR_APPROVAL, JobStatus.REJECTED)}:
            job.error_message = f"Internal error: {e}"
            job.status = JobStatus.FAILED.value
            job.progress = 100
            job.finished_at = datetime.now(timezone.utc)
            add_event(db, job, f"Internal error: {e}", level="error", details={"trace": traceback.format_exc()[-3000:]})
            job_notify(db, job, f"{job.id} repair failed", f"Internal error: {e}", kind="error")
    finally:
        db.close()


def run_repair_job(db: Session, job: RepairJob) -> None:
    """Run a repair on a decrypted working copy of the project that is shredded when the job ends."""
    from .vault import source_workspace

    with source_workspace(job.project) as root:
        _run_repair_job(db, job, root)


def _run_repair_job(db: Session, job: RepairJob, root: Path) -> None:
    project = job.project
    issue = job.issue
    provider = get_provider()
    job.ai_provider = provider.name
    job.ai_model = provider.model
    job.demo_mode = provider.is_mock
    db.commit()

    # ---------------------------------------------------------------- 1. ANALYZING
    set_status(db, job, JobStatus.ANALYZING,
               "AI analysis started" + (" (built-in offline engine)" if provider.is_mock
                                        else f" with the cloud AI engine ({provider.model})"))
    if not root.exists():
        _fail(db, job, "Project source code is missing. Upload a ZIP, import from GitHub, or use the demo project.")
        return

    injections = scan_text(issue.error_log, "error_log") + scan_text(issue.description, "description") \
        + scan_text(issue.title, "title")
    job.injection_findings = injections
    if injections:
        add_event(db, job, f"Detected {len(injections)} instruction(s) hidden in the customer content. "
                           "They are treated as untrusted data and will not be followed.", level="warning",
                  stage="SECURITY", details={"findings": injections})
        audit(db, "security.prompt_injection_detected", job.owner_id, "job", job.id, {"count": len(injections)},
              security=True, commit=False)

    ctx = build_context(root, project.framework, issue.title, issue.description, issue.error_log,
                        issue.category, issue.severity)
    try:
        analysis = provider.analyze(ctx)
        _record_usage(db, job, provider, "analysis", analysis.usage)
    except ProviderError as e:
        _record_usage(db, job, provider, "analysis", None, success=False)
        db.commit()
        if not (e.unavailable and not provider.is_mock and get_settings().ai_fallback):
            _fail(db, job, f"AI analysis failed: {e}")
            return
        # The cloud AI could not be used at all: continue honestly with the built-in engine.
        from .ai.mock_provider import MockProvider

        log.warning("Cloud AI unavailable for %s (%s); using the built-in engine", job.id, e)
        provider = MockProvider()
        job.ai_provider, job.ai_model, job.demo_mode = provider.name, provider.model, True
        add_event(db, job, f"Cloud AI unavailable: {e.reason}. Continuing with the built-in repair engine; every fix is "
                           "still verified by the same before-and-after tests.", level="warning", stage="ANALYZING")
        from .events import notify_admins_once

        notify_admins_once(db, "ai-unavailable", "Cloud AI unavailable",
                           f"Repairs are using the built-in engine because {e.reason}. Check the AI account.")
        try:
            analysis = provider.analyze(ctx)
            _record_usage(db, job, provider, "analysis", analysis.usage)
        except ProviderError as e2:
            db.commit()
            _fail(db, job, f"Cloud AI unavailable ({e.reason}) and the built-in engine could not analyse this issue: {e2}")
            return
    row = AIAnalysis(job_id=job.id, provider=provider.name, model=provider.model, is_mock=provider.is_mock,
                     error_summary=analysis.error_summary, root_cause=analysis.root_cause,
                     explanation=analysis.explanation, affected_files=analysis.affected_files,
                     affected_functions=analysis.affected_functions, proposed_solution=analysis.proposed_solution,
                     potential_risks=analysis.potential_risks, recommended_tests=analysis.recommended_tests,
                     complexity=analysis.complexity, confidence=analysis.confidence, raw=analysis.raw)
    db.add(row)
    db.commit()
    add_event(db, job, "Analysis complete (unverified hypothesis until tests confirm it).", level="success",
              stage="ANALYZING", details={"root_cause": analysis.root_cause, "affected_files": analysis.affected_files})
    job_notify(db, job, f"Analysis finished for {job.id}", analysis.error_summary, kind="info")

    # ---------------------------------------------------------------- 2. TWIN
    twin: Twin | None = None
    twin_row: TwinEnvironment | None = None
    try:
        try:
            runner = select_runner(project.is_demo, twin_id="")
        except RunnerUnavailable as e:
            _fail(db, job, str(e))
            return
        job.runner = runner.name
        twin = create_twin(root, runner)
        twin_row = _twin_row(db, job, twin)
        audit(db, "twin.created", job.owner_id, "twin", twin.twin_id, {"runner": runner.name, "job": job.id},
              security=True, commit=False)
        set_status(db, job, JobStatus.TWIN_CREATED,
                   f"Error Twin {twin.twin_id} created ({runner.isolation}). {twin.files_copied} files copied, "
                   f"{len(twin.files_excluded)} excluded, {len(twin.mocks)} external dependencies mocked.",
                   level="success", details={"twin_id": twin.twin_id, "mocks": twin.mocks,
                                             "excluded": twin.files_excluded[:20],
                                             "synthetic_env": sorted(twin.synthetic_env)})
        if runner.name == "docker" and (twin.workspace / "requirements.txt").exists():
            add_event(db, job, "Installing approved dependencies (binary wheels only, no install scripts).", stage="TWIN_CREATED")
            reqs = _approved_requirements(twin.workspace / "requirements.txt")
            if reqs:
                res = twin.install_packages(reqs)
                if res.exit_code != 0:
                    _fail(db, job, "Dependency installation in the Error Twin failed:\n" + res.stdout[-1500:])
                    return

        # ---------------------------------------------------------------- 3. REPRODUCING
        set_status(db, job, JobStatus.REPRODUCING, "Preparing a failing reproduction test from the error report.")
        repro_rel = f"{twin.test_dir}/{REPRO_FILENAME}" if twin.test_dir else REPRO_FILENAME
        repro_targets = [repro_rel]
        regression_rel_ignore = [repro_rel]
        reg_targets = [twin.test_dir] if twin.test_dir else ["."]
        reg_ignore = regression_rel_ignore + ["_fd_twin", ".deps"]
        regression_before: PytestRun | None = None
        repro: ReproTest | None = None
        customer_test = (getattr(issue, "repro_test", "") or "").strip()
        if customer_test:
            try:
                validate_repro_test(customer_test)
            except FixRejected as e:
                _needs_investigation(db, job, f"The reproduction test you supplied cannot be used: {e}",
                                     "Fix the test (it must be a pytest file with at least one test_ function) and submit again.")
                return
            repro = ReproTest(content=customer_test, explanation="Reproduction test supplied by the customer.")
            add_event(db, job, "Using the reproduction test supplied with the issue.", stage="REPRODUCING")
        else:
            try:
                repro = provider.generate_reproduction_test(ctx, analysis, repro_rel)
                _record_usage(db, job, provider, "reproduction", repro.usage)
                validate_repro_test(repro.content)
            except (ProviderError, FixRejected) as e:
                db.commit()
                repro = None
                if provider.is_mock:
                    # Built-in engine: a test that already fails in the customer's own suite is the best evidence.
                    regression_before = twin.run_pytest(reg_targets, ignore=reg_ignore, label="regression-before")
                    failing = _failing_node_ids(twin.workspace, regression_before)
                    if failing:
                        repro_targets = failing[:20]
                        repro = ReproTest(content="", explanation="Failing test(s) already present in the project's suite.")
                        add_event(db, job, f"No new test needed: {len(failing)} test(s) in your own suite already fail "
                                           "and are used as the reproduction.", stage="REPRODUCING",
                                  details={"tests": failing[:20]})
                if repro is None:
                    _needs_investigation(
                        db, job, f"No failing test reproduces this bug yet ({e}).",
                        "Add a short pytest test that fails because of this bug (the issue form has a template), or "
                        "a failing test in your project's tests folder, then submit again. The built-in engine needs "
                        "one failing test as proof of the bug; it never guesses.")
                    return
        if repro.content:
            (twin.workspace / repro_rel).write_text(repro.content, encoding="utf-8")
            add_event(db, job, f"Reproduction test written to {repro_rel}; running it against the original code.",
                      stage="REPRODUCING", details={"test": repro.content})

        repro_before = twin.run_pytest(repro_targets, label="repro-before")
        _store_test(db, job, "before", "reproduction", repro_before)
        if not repro_before.executed or repro_before.timed_out:
            _needs_investigation(db, job, "The reproduction test could not execute in the twin "
                                          f"(pytest exit code {repro_before.exit_code}).",
                                 "Check that the project's dependencies are listed in requirements.txt and provide steps to reproduce.")
            return
        if repro_before.outcome == "passed":
            _needs_investigation(db, job, "The reproduction test PASSED on the original code, so the reported bug "
                                          "was not reproduced in the Error Twin.",
                                 "Share the exact request/input that triggers the error, environment details, and complete logs.")
            return
        add_event(db, job, f"Bug reproduced: {repro_before.failed + repro_before.errors} reproduction test(s) fail on "
                           "the original code.", level="success", stage="REPRODUCING",
                  details={"tests": repro_before.tests})
        job_notify(db, job, f"Bug reproduced for {job.id}", "The reported error was reproduced inside the Error Twin.", "info")

        if regression_before is None:
            regression_before = twin.run_pytest(reg_targets, ignore=reg_ignore, label="regression-before")
        _store_test(db, job, "before", "regression", regression_before)
        if regression_before.total and regression_before.errors == regression_before.total:
            first = next((t["message"] for t in regression_before.tests if t["message"]), "")
            _needs_investigation(db, job, "Every existing test errors inside the Error Twin before any change "
                                          f"({first[:200] or 'setup error'}). That points to a missing setting or "
                                          "dependency, not to the reported bug, so no fix was attempted.",
                                 "Check requirements.txt and any settings the tests need, then submit again.")
            return

        # ---------------------------------------------------------------- 3b. BUG REGION ISOLATION
        _localize(db, job, twin, repro_targets, reg_targets, ctx)

        # ---------------------------------------------------------------- 3c. BUILT-IN REPAIR ENGINE (no AI, no cost)
        search_proposal: FixProposal | None = None
        search_info: dict | None = None
        if provider.is_mock and not getattr(provider, "has_recipe", lambda c: False)(ctx):
            search_proposal, search_info = _search_fix(db, job, twin, ctx, repro_targets, reg_targets, reg_ignore,
                                                       regression_before, repro_before, row)
            if search_proposal is None:
                return

        # ---------------------------------------------------------------- 4. FIX + 5. TESTING (up to 2 attempts)
        max_attempts = 1 if provider.is_mock or search_proposal is not None else 2
        previous = ""
        for attempt in range(1, max_attempts + 1):
            try:
                if search_proposal is not None:
                    proposal = search_proposal
                else:
                    proposal = provider.generate_fix(ctx, analysis, repro, repro_before.log, previous)
                    _record_usage(db, job, provider, "fix", proposal.usage)
                changes = validate_and_apply(twin.workspace, proposal.edits)
            except (ProviderError, FixRejected) as e:
                db.commit()
                if attempt < max_attempts:
                    previous = f"Rejected by safeguards: {e}"
                    add_event(db, job, f"Fix attempt {attempt} rejected: {e}. Retrying.", level="warning", stage="FIX_GENERATED")
                    continue
                _fail(db, job, f"No acceptable fix was produced: {e}")
                return
            db.query(CodeChange).filter(CodeChange.job_id == job.id).delete()
            for ch in changes:
                db.add(CodeChange(job_id=job.id, file_path=ch.path, diff=ch.diff, before_content=ch.before,
                                  after_content=ch.after, lines_added=ch.added, lines_removed=ch.removed))
            job.patch_text = "".join(ch.diff for ch in changes)
            db.commit()
            set_status(db, job, JobStatus.FIX_GENERATED,
                       f"Fix attempt {attempt} applied inside the twin: {len(changes)} file(s), "
                       f"+{sum(c.added for c in changes)}/-{sum(c.removed for c in changes)} lines. "
                       "Production code is untouched.", level="success",
                       details={"explanation": proposal.explanation, "files": [c.path for c in changes]})
            job_notify(db, job, f"Fix generated for {job.id}", proposal.explanation[:300], "info")

            set_status(db, job, JobStatus.TESTING, "Re-running the reproduction test and the regression suite.")
            repro_after = twin.run_pytest(repro_targets, label="repro-after")
            _store_test(db, job, "after", "reproduction", repro_after)
            regression_after = twin.run_pytest(reg_targets, ignore=reg_ignore, label="regression-after")
            _store_test(db, job, "after", "regression", regression_after)

            verdict = evaluate(repro_before, repro_after, regression_before, regression_after)
            warnings = scan_patch(changes)
            job.security_warnings = warnings
            repro_text = repro.content or ("# Existing failing test(s) in your suite used as the reproduction:\n"
                                           + "\n".join(f"#   {t}" for t in repro_targets))
            report = _build_report(job, verdict, repro_before, repro_after, regression_before, regression_after,
                                   changes, repro_text, twin)
            db.add(report)
            db.commit()
            if verdict["verified"]:
                row.verified_by_tests = True
                db.commit()
                _quality(db, job, row, changes, verdict, repro_before, repro_after, regression_before,
                         regression_after, repro_text, search_info)
                mock_calls = twin.mock_calls()[:20]
                _destroy_twin(db, job, twin, twin_row)  # evidence is stored; delete the twin before handing over
                set_status(db, job, JobStatus.VERIFIED, "Verification passed: " + verdict["summary"], level="success",
                           details={"checks": verdict["checks"], "mock_calls": mock_calls})
                job_notify(db, job, f"Fix verified for {job.id}", verdict["summary"], "success")
                set_status(db, job, JobStatus.WAITING_FOR_APPROVAL,
                           "Waiting for customer approval. Nothing is merged or deployed without it.")
                job_notify(db, job, f"Approval required: {job.id}",
                           "Review the verified fix, test evidence and diff, then approve or reject.", "warning")
                audit(db, "job.verified", job.owner_id, "job", job.id, {"files": [c.path for c in changes]})
                return
            add_event(db, job, f"Attempt {attempt} did not verify: {verdict['summary']}", level="warning", stage="TESTING",
                      details={"checks": verdict["checks"]})
            revert(twin.workspace, changes)
            previous = (f"Your edits: {[c.path for c in changes]}\nDiff:\n{job.patch_text}\n"
                        f"Reproduction after fix:\n{repro_after.log[-3000:]}\nRegression after fix:\n{regression_after.log[-2000:]}")
            if attempt < max_attempts:
                add_event(db, job, f"Reverted attempt {attempt}; generating fix attempt {attempt + 1}.", stage="TESTING")
                continue
            _fail(db, job, "The proposed fix did not pass verification: " + verdict["summary"])
            return
    finally:
        _destroy_twin(db, job, twin, twin_row)


def _localize(db: Session, job: RepairJob, twin: Twin, repro_targets: list[str], reg_targets: list[str], ctx) -> None:
    """Spectrum-based fault localization inside the twin; never blocks the repair if it cannot run."""
    from .ai.llm_provider import focused_sources
    from .localization import isolate_bug_regions

    add_event(db, job, "Bug Region Isolation: tracing which code lines each test executes inside the twin.",
              stage="LOCALIZING")
    try:
        # pytest runs only the file when given both a file and its folder, so never pass both
        covered = all(any(t in (".", "") or r.startswith(t.rstrip("/") + "/") for t in reg_targets)
                      for r in repro_targets)
        targets = list(reg_targets) if covered else [*repro_targets, *reg_targets]
        run, trace = twin.run_traced(targets, ignore=["_fd_twin", ".deps"])
        frames = [(f.project_file, f.line) for f in ctx.frames if f.project_file]
        result = isolate_bug_regions(twin.workspace, trace, frames)
        data = result.to_dict()
        if result.status == "ok":
            full_chars = sum(len(v) for v in ctx.relevant_files.values())
            ctx.bug_regions = result.focus_text()
            best = result.regions[0].score
            ctx.region_files = sorted({r.file for r in result.regions if r.score >= best - 1e-9})
            focused_chars = sum(len(v) for v in focused_sources(ctx).values()) + len(ctx.bug_regions)
            data["context_chars_full"] = full_chars
            data["context_chars_focused"] = focused_chars
            top = result.regions[0]
            add_event(db, job, f"Bug region isolated: {top.file} :: {top.function}, lines {top.start}-{top.end} "
                               f"(Ochiai {top.score:.2f}). {len(result.regions)} region(s), "
                               f"{result.isolated_lines} of {result.app_lines_total} application lines "
                               f"({result.reduction_pct}% of the code set aside).",
                      level="success", stage="LOCALIZING",
                      details={"regions": [{"file": r.file, "function": r.function, "start": r.start,
                                            "end": r.end, "score": r.score} for r in result.regions]})
        else:
            add_event(db, job, f"Bug Region Isolation skipped: {result.message}", level="warning", stage="LOCALIZING")
        job.localization = data
        db.commit()
    except Exception as e:  # localization is an aid, not a gate
        db.rollback()
        add_event(db, job, f"Bug Region Isolation could not run: {e}", level="warning", stage="LOCALIZING")


def _failing_node_ids(workspace: Path, run: PytestRun) -> list[str]:
    """pytest node ids (path/to/test_x.py::Class::name) of the failed tests in a JUnit result."""
    out = []
    for t in run.tests:
        if t["outcome"] not in ("failed", "error"):
            continue
        parts = [p for p in t["classname"].split(".") if p]
        for i in range(len(parts), 0, -1):
            rel = "/".join(parts[:i]) + ".py"
            if (workspace / rel).is_file():
                out.append("::".join([rel, *parts[i:], t["name"]]))
                break
    return sorted(set(out))


def _search_fix(db: Session, job: RepairJob, twin: Twin, ctx, repro_targets, reg_targets, reg_ignore,
                regression_before: PytestRun, repro_before: PytestRun, analysis_row: AIAnalysis):
    """Built-in repair engine: try fix patterns on the isolated bug region, best first, inside the twin."""
    from .repair.search import edits_from_texts, search_repair

    loc = job.localization or {}
    ranked = list(loc.get("ranked_lines") or [])
    if not ranked:  # no trace: fall back to the stack trace lines
        ranked = [{"file": f.project_file, "line": f.line, "score": 0.5} for f in ctx.frames if f.project_file]
    add_event(db, job, "Built-in repair engine: trying known fix patterns on the most suspicious lines, best first. "
                       "No AI service is used.", stage="SEARCHING")

    def progress(done: int, total: int) -> None:
        add_event(db, job, f"Repair search: {done} of {total} candidate fixes tested.", stage="SEARCHING")

    issue = job.issue
    issue_text = f"{issue.title}\n{issue.description}\n{issue.error_log[-4000:]}" if issue else ""
    sr = search_repair(twin, ranked, repro_targets, reg_targets, reg_ignore, regression_before,
                       repro_before.duration, issue_text=issue_text, progress=progress)
    info = sr.to_dict()
    job.repair_search = info
    db.commit()
    if not sr.found:
        _needs_investigation(
            db, job, f"The built-in repair engine could not find a verified fix: {sr.stopped} "
                     f"({sr.generated} candidates from {len(ranked)} suspicious lines, {info['seconds']}s).",
            "This bug needs a change larger than one fix pattern (for example new logic or several coordinated "
            "edits). A developer can start from the isolated bug region shown on this page, or the AI engine can "
            "be enabled for this job.")
        return None, info
    c = sr.found
    if sr.confidence == "low":
        import difflib as _dl
        original = (twin.workspace / c.file).read_text(encoding="utf-8")
        diff = "".join(_dl.unified_diff(original.splitlines(True), c.new_source.splitlines(True),
                                        f"a/{c.file}", f"b/{c.file}"))
        analysis_row.root_cause = (f"Most likely: {c.info.title.lower()} at {c.file}:{c.line} in {c.function}(): "
                                   f"`{c.before}` -> `{c.after}` (not confirmed).")
        db.commit()
        add_event(db, job, f"Suggested fix found but NOT delivered: the tests cannot confirm it is the right one "
                           f"({'; '.join(sr.confidence_reasons)}).", level="warning", stage="SEARCHING",
                  details={"suggested_patch": diff})
        _needs_investigation(
            db, job,
            f"The engine found a change that passes every test, but it is not delivered because the tests cannot "
            f"confirm it is the right fix: {'; '.join(sr.confidence_reasons)}.\n\nSuggested fix "
            f"({c.info.title}, {c.file}:{c.line}):\n{diff}",
            "Add one more assertion to the failing test that checks the behaviour at this place (for example the "
            "exact value expected), then submit again: with a stronger test the engine can verify and deliver the "
            "fix. Or a developer can apply the suggested fix after review.")
        return None, info
    original = (twin.workspace / c.file).read_text(encoding="utf-8")
    edits = edits_from_texts(c.file, original, c.new_source)
    pat = c.info
    explanation = (f"{pat.title} in {c.file}:{c.line} ({c.function}): `{c.before}` -> `{c.after}`. {pat.why} "
                   f"Found after testing {sr.tried} candidate fix(es) in {info['seconds']}s.")
    analysis_row.root_cause = f"{pat.title} at {c.file}:{c.line} in {c.function}(): `{c.before}` should be `{c.after}`."
    analysis_row.explanation = pat.why
    analysis_row.proposed_solution = f"Change `{c.before}` to `{c.after}`."
    analysis_row.affected_files = [c.file]
    analysis_row.affected_functions = [c.function]
    analysis_row.confidence = 0.8
    analysis_row.complexity = "low"
    analysis_row.raw = dict(analysis_row.raw or {}, repair_search=info.get("fix"))
    db.commit()
    add_event(db, job, f"Candidate fix found by the built-in engine after {sr.tried} tries: {c.describe()}.",
              level="success", stage="SEARCHING", details=info.get("fix"))
    return FixProposal(edits=edits, explanation=explanation), info


def _quality(db: Session, job: RepairJob, analysis_row, changes, verdict, rb, ra, gb, ga, repro_text, search_info):
    from .repair.quality import build_quality_report

    try:
        job.quality = build_quality_report(job, analysis_row, changes, verdict, rb, ra, gb, ga, repro_text, search_info)
        db.commit()
        met = sum(1 for s in job.quality["standards"] if s["met"])
        add_event(db, job, f"Quality report: {met}/{len(job.quality['standards'])} standard checks met "
                           f"({job.quality['verdict']}).", level="success" if met == len(job.quality["standards"])
                  else "warning", stage="TESTING")
    except Exception as e:  # noqa: BLE001 - the report is evidence, not a gate
        db.rollback()
        log.exception("quality report failed")
        add_event(db, job, f"Quality report could not be built: {e}", level="warning", stage="TESTING")


def _approved_requirements(req_file: Path) -> list[str]:
    """Only plain `name[==version]` requirements from PyPI; URLs, VCS, local paths and options are dropped."""
    import re

    ok = []
    for line in req_file.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.split("#", 1)[0].strip()
        if re.fullmatch(r"[A-Za-z0-9_.\-]+(\[[A-Za-z0-9_,\-]+\])?\s*((==|>=|<=|~=|>|<|!=)\s*[0-9A-Za-z.*\-+]+\s*,?\s*)*", line):
            ok.append(line)
    return ok


def evaluate(repro_before: PytestRun, repro_after: PytestRun, reg_before: PytestRun, reg_after: PytestRun) -> dict:
    before_pass = {t["classname"] + "::" + t["name"] for t in reg_before.tests if t["outcome"] == "passed"}
    after_state = {t["classname"] + "::" + t["name"]: t["outcome"] for t in reg_after.tests}
    newly_broken = sorted(n for n in before_pass if after_state.get(n) != "passed")
    pre_existing = sorted({t["classname"] + "::" + t["name"] for t in reg_before.tests if t["outcome"] in ("failed", "error")})
    reg_executed = reg_after.executed or reg_before.outcome == "no_tests"
    checks = [
        {"name": "Reproduction test executed before the fix", "passed": repro_before.executed},
        {"name": "Reproduction test failed before the fix", "passed": repro_before.outcome in ("failed", "error") and repro_before.executed},
        {"name": "Reproduction test executed after the fix", "passed": repro_after.executed},
        {"name": "Reproduction test passes after the fix", "passed": repro_after.outcome == "passed" and repro_after.executed},
        {"name": "Regression suite executed", "passed": reg_executed},
        {"name": "No previously passing test now fails", "passed": not newly_broken and reg_executed,
         "detail": ", ".join(newly_broken)},
        {"name": "No test run timed out", "passed": not (repro_after.timed_out or reg_after.timed_out)},
    ]
    verified = all(c["passed"] for c in checks)
    if verified:
        summary = (f"reproduction test failed before and passes after the fix; "
                   f"{reg_after.passed}/{reg_after.total} regression tests pass")
        if pre_existing:
            summary += f" ({len(pre_existing)} failure(s) already existed before the fix)"
    else:
        summary = "; ".join(c["name"] + " - NO" + (f" ({c['detail']})" if c.get("detail") else "")
                            for c in checks if not c["passed"])
    return {"verified": verified, "checks": checks, "summary": summary, "pre_existing_failures": pre_existing,
            "newly_broken": newly_broken}


def _build_report(job, verdict, rb, ra, gb, ga, changes, repro_content, twin) -> VerificationReport:
    payload = {
        "job_id": job.id, "status": "VERIFIED" if verdict["verified"] else "FAILED",
        "repro_before": rb.outcome, "repro_after": ra.outcome, "regression_before": gb.summary(),
        "regression_after": ga.summary(), "modified_files": [c.path for c in changes],
        "patch_sha_input": "".join(c.diff for c in changes), "twin_id": twin.twin_id, "runner": twin.runner.name,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    return VerificationReport(
        job_id=job.id, status=payload["status"], summary=verdict["summary"],
        checks=verdict["checks"] + [{"name": "Pre-existing failures (not caused by fix)", "passed": True,
                                     "detail": ", ".join(verdict["pre_existing_failures"]) or "none", "info": True}],
        repro_before=rb.outcome, repro_after=ra.outcome, regression_before=gb.summary(),
        regression_after=ga.summary(), modified_files=[c.path for c in changes],
        reproduction_test=repro_content, signature=sign_record(payload),
    )
