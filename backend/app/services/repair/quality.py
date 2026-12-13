"""Fix quality report: the evidence a reviewer needs to accept a fix.

Built for every verified fix (built-in engine or AI). It records:
* defect classification: ODC defect type, IEEE 1044 anomaly fields, CWE id where one applies
* verification evidence: reproduction test before/after, full regression suite before/after
* static analysis of the changed files before and after the fix (project rules, Bandit, Semgrep)
* change size, cyclomatic complexity of every touched function, and PEP 8 style checks on added lines
* a checklist mapped to ISO/IEC 25010 quality characteristics, ISO/IEC/IEEE 29119 (testing) and
  ISO/IEC/IEEE 14764 (corrective maintenance)
* a ready-to-use Conventional Commits message, a pull-request description and the regression test to keep

"Aligned with" a standard means the evidence that standard asks for is present; it is not a certification.
"""
from __future__ import annotations

import ast
import re
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from ...config import get_settings
from .operators import PATTERNS
from .search import complexity

settings = get_settings()

CATEGORY_ODC = {
    "runtime": ("Algorithm", "Logic"), "logic": ("Algorithm", "Logic"), "data": ("Assignment", "Data"),
    "database": ("Interface", "Data"), "api": ("Interface", "Interface"), "ui": ("Function", "Interface"),
    "performance": ("Algorithm", "Performance"), "security": ("Checking", "Security"),
    "integration": ("Interface", "Interface"), "configuration": ("Build/Package/Merge", "Configuration"),
}


def _added_lines(diff: str) -> list[str]:
    return [l[1:] for l in diff.splitlines() if l.startswith("+") and not l.startswith("+++")]


def _edits_existing(line: str, removed: list[str]) -> bool:
    """True when an added line is an edited version of a removed line (same indentation and first word)."""
    head = line.strip().split(" ", 1)[0]
    indent = len(line) - len(line.lstrip())
    return any(len(r) - len(r.lstrip()) == indent and r.strip().split(" ", 1)[0] == head for r in removed)


def _style(changes) -> list[dict]:
    checks = []
    for ch in changes:
        added = _added_lines(ch.diff)
        removed = [l[1:] for l in ch.diff.splitlines() if l.startswith("-") and not l.startswith("---")]
        existing = ch.before.splitlines()
        longest = max((len(l) for l in existing), default=79)
        limit = max(79, longest)
        uses_tabs = any(l.startswith("\t") for l in existing)
        checks += [
            {"name": f"{ch.path}: no trailing whitespace on added lines (PEP 8)",
             "passed": not any(l != l.rstrip() for l in added)},
            {"name": f"{ch.path}: indentation matches the file ({'tabs' if uses_tabs else 'spaces'})",
             "passed": all((not l.startswith(" ")) if uses_tabs else (not l.startswith("\t")) for l in added)},
            {"name": f"{ch.path}: new lines within the file's line length ({limit} chars); edited lines within 120",
             "passed": all(len(l) <= (120 if l.strip() and _edits_existing(l, removed) else limit) for l in added)},
        ]
        if ch.path.endswith(".py"):
            try:
                ast.parse(ch.after)
                ok = True
            except SyntaxError:
                ok = False
            checks.append({"name": f"{ch.path}: file parses as valid Python", "passed": ok})
            new_imports = [l.strip() for l in added if re.match(r"\s*(import|from)\s", l)]
            for imp in new_imports:
                m = re.match(r"import (\w+)$", imp)
                used = bool(m) and len(re.findall(rf"\b{m.group(1)}\.", ch.after)) > 0
                checks.append({"name": f"{ch.path}: new import is used ({imp})", "passed": used or not m})
    return checks


def _functions_touched(ch) -> list[str]:
    names: set[str] = set()
    try:
        tree = ast.parse(ch.after)
    except SyntaxError:
        return []
    changed: set[int] = set()
    ln = 0
    for line in ch.diff.splitlines():
        m = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)", line)
        if m:
            ln = int(m.group(1))
            continue
        if line.startswith("+") and not line.startswith("+++"):
            changed.add(ln)
            ln += 1
        elif line.startswith("-") and not line.startswith("---"):
            changed.add(ln)
        elif ln:
            ln += 1
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if any(n.lineno <= c <= (n.end_lineno or n.lineno) for c in changed):
                names.add(n.name)
    return sorted(names)


def _static_analysis(changes) -> dict:
    """Run the project scanner (with Bandit/Semgrep when installed) on the changed files before and after."""
    from ..security.scanner import scan_project
    from ..vault import shred_tree

    work = Path(settings.storage_dir) / "work" / f"q-{uuid.uuid4().hex[:10]}"
    result = {"tools": [], "unavailable": [], "new_findings": [], "resolved_findings": [], "ran": False}
    try:
        for side in ("before", "after"):
            for ch in changes:
                p = work / side / ch.path
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(getattr(ch, side), encoding="utf-8")
        from concurrent.futures import ThreadPoolExecutor

        with ThreadPoolExecutor(max_workers=2) as pool:  # before and after are scanned at the same time
            futures = {side: pool.submit(scan_project, work / side, True) for side in ("before", "after")}
            scans = {side: f.result() for side, f in futures.items()}
        key = lambda f: (f["file"], f.get("rule", ""), f.get("title", ""))  # noqa: E731
        before = Counter(key(f) for f in scans["before"]["findings"])
        after = Counter(key(f) for f in scans["after"]["findings"])
        by_key = {key(f): f for side in scans.values() for f in side["findings"]}
        result["new_findings"] = [dict(by_key[k], count=n) for k, n in (after - before).items()]
        result["resolved_findings"] = [dict(by_key[k], count=n) for k, n in (before - after).items()]
        result["tools"] = scans["after"]["tools_run"]
        result["unavailable"] = [u for u in scans["after"]["tools_unavailable"] if u.get("tool") != "pip-audit"]
        result["ran"] = True
    except Exception as e:  # noqa: BLE001 - the report must not fail the job
        result["error"] = str(e)[:300]
    finally:
        shred_tree(work)
    return result


def _commit_message(scope: str, subject: str, body: str, job_id: str) -> str:
    subject = subject.strip().rstrip(".")
    subject = subject[0].lower() + subject[1:] if subject else "correct defect"
    head = f"fix({scope}): {subject}" if scope else f"fix: {subject}"
    if len(head) > 72:
        head = head[:69].rstrip() + "..."
    return f"{head}\n\n{body.strip()}\n\nRefs: {job_id}"


def build_quality_report(job, analysis_row, changes, verdict: dict, repro_before, repro_after, reg_before,
                         reg_after, repro_content: str, search: dict | None, run_static: bool = True) -> dict:
    issue = job.issue
    fix = (search or {}).get("fix")
    pattern = PATTERNS.get(fix["pattern"]) if fix else None
    category = (issue.category if issue else "runtime") or "runtime"
    odc, ieee_type = CATEGORY_ODC.get(category, ("Algorithm", "Logic"))
    if pattern:
        odc = pattern.odc
    cwe = {"id": pattern.cwe, "name": pattern.cwe_name} if pattern and pattern.cwe else None

    # ------------------------------------------------------------------------------------- the change
    files = [c.path for c in changes]
    added = sum(c.added for c in changes)
    removed = sum(c.removed for c in changes)
    complexity_rows = []
    for ch in changes:
        for fn in _functions_touched(ch):
            b, a = complexity(ch.before, fn), complexity(ch.after, fn)
            complexity_rows.append({"file": ch.path, "function": fn, "before": b, "after": a})
    complexity_ok = all(r["after"] is None or r["before"] is None or r["after"] <= r["before"] + 2
                        for r in complexity_rows)
    style = _style(changes)
    static = _static_analysis(changes) if run_static else {"ran": False, "tools": [], "new_findings": [],
                                                              "resolved_findings": [], "unavailable": []}
    high_new = [f for f in static["new_findings"] if f.get("severity") in ("critical", "high", "medium")]

    # ------------------------------------------------------------------------------------- verification
    reg_total = reg_after.total
    newly_broken = verdict.get("newly_broken", [])
    pre_existing = verdict.get("pre_existing_failures", [])

    where = f"{fix['file']}:{fix['line']} in {fix['function']}()" if fix else ", ".join(files)
    if fix:
        root_cause = (f"{pattern.title} at {where}: `{fix['before']}` should be `{fix['after']}`. {pattern.why}")
    else:
        root_cause = (analysis_row.root_cause if analysis_row else "") or "See the analysis."

    standards = [
        {"standard": "ISO/IEC 25010:2023", "characteristic": "Functional suitability: functional correctness",
         "evidence": f"reproduction test {repro_before.outcome} before the fix and {repro_after.outcome} after it",
         "met": repro_before.outcome in ("failed", "error") and repro_after.outcome == "passed"},
        {"standard": "ISO/IEC 25010:2023", "characteristic": "Reliability: faultlessness (no regressions)",
         "evidence": f"{reg_after.passed}/{reg_total} existing tests pass; {len(newly_broken)} newly broken",
         "met": not newly_broken},
        {"standard": "ISO/IEC 25010:2023", "characteristic": "Security: integrity",
         "evidence": (f"{len(static['new_findings'])} new static-analysis finding(s) "
                      f"({', '.join(static['tools']) or 'project rules'})") if static.get("ran")
                     else "static analysis not run", "met": bool(static.get("ran")) and not high_new},
        {"standard": "ISO/IEC 25010:2023", "characteristic": "Maintainability: modifiability",
         "evidence": f"{len(files)} file(s), +{added}/-{removed} lines; complexity "
                     + ("not increased" if complexity_ok else "increased"),
         "met": added + removed <= max(10, settings.max_fix_changed_lines // 4) and complexity_ok},
        {"standard": "ISO/IEC 25010:2023", "characteristic": "Compatibility: no dependency or interface change",
         "evidence": "no requirements, configuration or test files changed (enforced by the fix guard)", "met": True},
        {"standard": "ISO/IEC/IEEE 29119-3", "characteristic": "Test documentation",
         "evidence": "reproduction test, before/after results and full logs stored and signed", "met": True},
        {"standard": "ISO/IEC/IEEE 14764", "characteristic": "Corrective maintenance process",
         "evidence": "problem analysed, fix implemented in an isolated copy, verified, held for customer "
                     "approval; rollback = revert this single commit", "met": True},
        {"standard": "IEEE 1044 / ODC", "characteristic": "Defect classified",
         "evidence": f"type {ieee_type}, ODC {odc}" + (f", {cwe['id']}" if cwe else ""), "met": True},
        {"standard": "PEP 8", "characteristic": "Code style of added lines",
         "evidence": f"{sum(1 for c in style if c['passed'])}/{len(style)} style checks pass",
         "met": all(c["passed"] for c in style)},
    ]

    checklist = [
        {"item": "The bug is reproduced by an automated test before the fix", "met": standards[0]["met"]},
        {"item": "The same test passes after the fix", "met": repro_after.outcome == "passed"},
        {"item": "All previously passing tests still pass", "met": not newly_broken},
        {"item": "The fix is minimal and limited to the faulty code", "met": standards[3]["met"]},
        {"item": "No test, dependency, CI or secret file is modified", "met": True},
        {"item": "No new security finding of medium or higher severity", "met": standards[2]["met"]},
        {"item": "Added code follows the file's existing style", "met": standards[8]["met"]},
        {"item": "A regression test is supplied to keep in the test suite", "met": bool(repro_content)},
        {"item": "Root cause is documented", "met": bool(root_cause)},
    ]
    if fix:
        checklist.append({"item": "Fix found by automated search: a reviewer confirms it matches the intended "
                                  "behaviour (tests prove the behaviour they check, not every intention)",
                          "met": None})

    scope = Path(files[0]).with_suffix("").as_posix() if files else ""
    if fix:
        subject = f"{pattern.title.lower()} in {fix['function']}"
    else:
        subject = (issue.title if issue else "correct defect")
    body = (f"{root_cause}\n\nVerified in an isolated Error Twin: the reproduction test failed before and passes "
            f"after; {reg_after.passed}/{reg_total} existing tests pass.")
    commit = _commit_message(scope, subject, body, job.id)
    tools = ", ".join(static["tools"]) if static.get("ran") else "not run"
    pr = "\n".join([
        f"## Summary\n{issue.title if issue else 'Fix'} ({job.id})",
        f"\n## Root cause\n{root_cause}",
        "\n## Change\n" + "\n".join(f"- `{c.path}`: +{c.added}/-{c.removed}" for c in changes),
        "\n## Verification",
        f"- Reproduction test: {repro_before.outcome} before, {repro_after.outcome} after",
        f"- Regression suite: {reg_after.passed}/{reg_total} pass, {len(newly_broken)} newly broken"
        + (f", {len(pre_existing)} failing before the fix as well" if pre_existing else ""),
        f"- Static analysis ({tools}): {len(static['new_findings'])} new finding(s), "
        f"{len(static['resolved_findings'])} resolved",
        "\n## Classification",
        f"- ODC defect type: {odc}; IEEE 1044 type: {ieee_type}" + (f"; {cwe['id']} {cwe['name']}" if cwe else ""),
        "\n## Risk and rollback",
        "- Single focused change; no dependency, configuration or test changes.",
        "- Rollback: revert this commit.",
        "\n## Regression test\nThe reproduction test is attached so this bug stays fixed; add it to the test suite.",
    ])
    all_met = all(s["met"] for s in standards)
    return {
        "version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "engine": "built-in repair engine (fix patterns + verified search)" if fix else
                  (f"AI ({job.ai_model})" if not job.demo_mode else "built-in engine"),
        "cost_inr": 0 if job.demo_mode or fix else None,
        "defect": {"odc_type": odc, "ieee1044_type": ieee_type, "cwe": cwe, "severity": issue.severity if issue else "",
                   "category": category, "location": where, "pattern": pattern.title if pattern else None},
        "root_cause": root_cause,
        "change": {"files": files, "lines_added": added, "lines_removed": removed, "complexity": complexity_rows},
        "verification": {"reproduction_before": repro_before.outcome, "reproduction_after": repro_after.outcome,
                         "regression_passed": reg_after.passed, "regression_total": reg_total,
                         "newly_broken": newly_broken, "pre_existing_failures": pre_existing},
        "static_analysis": static,
        "style": style,
        "standards": standards,
        "checklist": checklist,
        "verdict": "ready for review" if all_met else "review the items marked not met",
        "commit_message": commit,
        "pr_description": pr,
        "regression_test": repro_content,
    }
