"""Bug scan orchestration: static analysis + security rules + safe runs in an Error Twin.

Produces findings ranked by severity. Findings backed by a failing test or a reproducible crash are
"fixable": the repair engine gets a ready-made failing test, so it can verify a fix.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from datetime import datetime, timezone

from ...config import get_settings
from ...database import SessionLocal
from ...models import BugScan, Project
from ..security.scanner import scan_project
from ..twin.engine import create_twin
from ..twin.runners import RunnerUnavailable, select_runner
from ..vault import source_workspace
from .probe import FD_PROBE
from .static_rules import static_scan

settings = get_settings()
log = logging.getLogger("fixdelivery.bugscan")
SEV_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}


def _phase(scan_id: int, text: str) -> None:
    """Show what the scan is doing (own short session so the UI can poll it)."""
    db = SessionLocal()
    try:
        s = db.get(BugScan, scan_id)
        if s and s.status == "running":
            s.summary = dict(s.summary or {}, phase=text)
            db.commit()
    finally:
        db.close()


def start_bug_scan(scan_id: int) -> None:
    threading.Thread(target=run_bug_scan, args=(scan_id,), daemon=True, name=f"bugscan-{scan_id}").start()


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:40] or "route"


def crash_repro_test(c: dict, kind: str) -> str:
    method, path = c["method"], c["path"]
    body = ", json={}" if method in ("POST", "PUT", "PATCH") else ""
    name = f"test_{method.lower()}_{_slug(path)}_does_not_crash"
    if kind == "Flask":
        return (f'from {c["module"]} import {c["app"]} as app\n\n\n'
                f"def {name}():\n"
                f"    app.testing = True\n"
                f"    response = app.test_client().open({path!r}, method={method!r}{body})\n"
                f"    assert response.status_code < 500, response.get_data(as_text=True)\n")
    return (f"from fastapi.testclient import TestClient\n\n"
            f'from {c["module"]} import {c["app"]} as app\n\n\n'
            f"def {name}():\n"
            f"    client = TestClient(app)\n"
            f"    response = client.request({method!r}, {path!r}{body})\n"
            f"    assert response.status_code < 500, response.text\n")


def _dynamic(root, project, notes: list, scan_id: int = 0) -> tuple[list[dict], dict]:
    findings: list[dict] = []
    info: dict = {"runner": None, "tests": None, "probe": None}
    try:
        runner = select_runner(project.is_demo, twin_id="")
    except RunnerUnavailable as e:
        notes.append(f"Runtime checks skipped: {e}")
        return findings, info
    from ..pipeline import _approved_requirements, _failing_node_ids

    twin = create_twin(root, runner)
    info["runner"] = runner.name
    try:
        if runner.name == "docker" and (twin.workspace / "requirements.txt").exists():
            reqs = _approved_requirements(twin.workspace / "requirements.txt")
            if reqs:
                _phase(scan_id, "Preparing the sealed test copy (installing your packages; cached after the first scan)")
                res = twin.install_packages(reqs)
                if res.exit_code != 0:
                    notes.append("Installing the project's dependencies failed, so runtime checks may be incomplete.")
        # 1. the project's own tests
        _phase(scan_id, "Running your tests")
        target = [twin.test_dir] if twin.test_dir else ["."]
        run = twin.run_pytest(target, ignore=["_fd_twin", ".deps"], label="bugscan-tests")
        info["tests"] = {"total": run.total, "passed": run.passed, "failed": run.failed, "errors": run.errors,
                         "outcome": run.outcome}
        failing = _failing_node_ids(twin.workspace, run)
        msgs = {t["classname"].split(".")[-1] + "::" + t["name"]: t.get("message", "") for t in run.tests}
        all_error = run.total and run.errors == run.total
        if all_error:
            first = next((t.get("message") for t in run.tests if t.get("message")), "")
            findings.append({"source": "tests", "rule": "TEST-SETUP", "title": "The test suite cannot start",
                             "severity": "high", "category": "setup", "file": "", "line": 0, "code": "",
                             "message": f"Every test errors before running ({first[:300]}). Usually a missing setting "
                                        "or dependency.", "fix_hint": "Check requirements.txt and the settings tests need.",
                             "confidence": 0.9, "fixable": False})
        else:
            if failing:
                names = [nid.split("/")[-1] for nid in failing]
                details = []
                for nid in failing[:10]:
                    msg = next((v for k, v in msgs.items() if nid.endswith(k.split("::")[-1])), "")
                    details.append(f"{nid}: {msg[:300]}")
                title = (f"Failing test: {names[0]}" if len(failing) == 1
                         else f"{len(failing)} tests fail: {', '.join(n.split('::')[-1] for n in names[:3])}"
                              + ("…" if len(failing) > 3 else ""))
                files = sorted({nid.split("::")[0] for nid in failing})
                findings.append({"source": "tests", "rule": "TEST-FAIL", "title": title,
                                 "severity": "critical", "category": "failing-test", "file": files[0], "line": 0,
                                 "code": "\n".join(failing[:10]), "message": "\n".join(details)[:1500],
                                 "fix_hint": "Fix with the repair engine: these failing tests are the proof it needs.",
                                 "confidence": 1.0, "fixable": True,
                                 "issue": {"title": title[:200], "category": "runtime", "severity": "high",
                                           "error_log": "\n".join(details)[:4000], "repro_test": "",
                                           "description": f"{len(failing)} of the project's own tests fail "
                                                          f"(found by Bug scan): " + ", ".join(names[:10])}})
        # 2. import and API crash probe
        _phase(scan_id, "Starting every module and calling every API route with test inputs")
        (twin.workspace / "_fd_twin" / "fd_probe.py").write_text(FD_PROBE, encoding="utf-8")
        out_rel = ".fd_reports/probe.json"
        twin.runner.run(twin.workspace, ["{python}", "_fd_twin/fd_probe.py", out_rel], twin.synthetic_env, 150)
        try:
            probe = json.loads((twin.workspace / out_rel).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            probe = {}
            notes.append("The runtime probe did not finish (the app may need services the twin does not provide).")
        info["probe"] = {"apps": probe.get("apps", []), "requests": probe.get("requests", 0),
                         "imports_failed": len(probe.get("imports", [])), "seconds": probe.get("seconds")}
        for imp in probe.get("imports", [])[:20]:
            fr = (imp.get("frames") or [{}])[-1]
            findings.append({"source": "runtime", "rule": "IMPORT-CRASH", "title": f"Module {imp['module']} crashes when imported",
                             "severity": "critical", "category": "crash", "file": fr.get("file", ""), "line": fr.get("line", 0),
                             "code": fr.get("code", ""), "message": imp["error"], "traceback": imp.get("traceback", ""),
                             "fix_hint": "Fix the error shown; nothing in this module can run until it is fixed.",
                             "confidence": 0.95, "fixable": False})
        kinds = {(a["module"], a["attr"]): a["kind"] for a in probe.get("apps", [])}
        for c in probe.get("crashes", [])[:30]:
            fr = (c.get("frames") or [{}])[-1]
            kind = kinds.get((c["module"], c["app"]), "FastAPI")
            repro = crash_repro_test(c, kind)
            where = f" in {fr.get('file')}:{fr.get('line')}" if fr.get("file") else ""
            findings.append({"source": "runtime", "rule": "API-CRASH",
                             "title": f"{c['method']} {c['path']} crashes the server{where}",
                             "severity": "high", "category": "crash", "file": fr.get("file", ""), "line": fr.get("line", 0),
                             "code": fr.get("code", ""), "message": c["error"], "traceback": c.get("traceback", ""),
                             "fix_hint": "A server should answer bad or unexpected input with a 4xx error, never crash. "
                                         "The repair engine can fix this: the failing test below is generated for you.",
                             "confidence": 0.9, "fixable": True, "repro_test": repro,
                             "issue": {"title": f"{c['method']} {c['path']} returns a server error",
                                       "category": "api", "severity": "high",
                                       "error_log": c.get("traceback") or c["error"], "repro_test": repro,
                                       "description": f"Bug scan: calling {c['method']} {c['path']} crashes the "
                                                      f"server ({c['error'][:200]})."}})
    finally:
        try:
            twin.destroy("bugscan")
        except Exception:  # noqa: BLE001
            pass
    return findings, info


def run_bug_scan(scan_id: int) -> None:
    db = SessionLocal()
    t0 = time.monotonic()
    try:
        scan = db.get(BugScan, scan_id)
        project = db.get(Project, scan.project_id)
        notes: list[str] = []
        findings: list[dict] = []
        with source_workspace(project) as root:
            # code reading (pyflakes, own patterns, Bandit/Semgrep) runs at the same time as the runtime checks
            box: dict = {}

            def read_code() -> None:
                try:
                    box["static"] = static_scan(root)
                    box["security"] = scan_project(root, run_external_tools=True)
                except Exception as e:  # noqa: BLE001
                    box["error"] = e

            reader = threading.Thread(target=read_code, daemon=True)
            reader.start()
            _phase(scan_id, "Reading the code and starting the sealed test copy")
            dyn, info = _dynamic(root, project, notes, scan_id)
            _phase(scan_id, "Finishing the code analysis")
            reader.join(timeout=600)
            if "error" in box:
                raise box["error"]
            st = box.get("static") or {"files": 0, "findings": [], "tools": []}
            sec = box.get("security") or {"findings": [], "tools_run": []}
            findings += st["findings"]
            for f in sec["findings"]:
                if f.get("severity") in ("critical", "high", "medium") and f.get("category") not in ("outdated_package", "eol_runtime"):
                    findings.append({"source": "security", "rule": f.get("rule", ""), "title": f.get("title", ""),
                                     "severity": f["severity"], "category": "security", "file": f.get("file", ""),
                                     "line": f.get("line") or 0, "code": "",
                                     "message": (f.get("detail") or "")[:600],
                                     "fix_hint": f.get("recommendation", "")[:400], "confidence": 0.8, "fixable": False,
                                     "tool": f.get("tool")})
            findings += dyn
        findings.sort(key=lambda f: (SEV_ORDER.get(f["severity"], 9), not f.get("fixable"), f.get("file", ""), f.get("line", 0)))
        for i, f in enumerate(findings):
            f["id"] = i + 1
        counts = {s: sum(1 for f in findings if f["severity"] == s) for s in SEV_ORDER}
        scan.findings = findings
        scan.summary = {"counts": counts, "total": len(findings), "fixable": sum(1 for f in findings if f.get("fixable")),
                        "files": st["files"], "tools": st["tools"] + sec.get("tools_run", []) +
                        (["project tests", "import + API crash probe"] if info.get("runner") else []),
                        "runtime": info, "notes": notes, "seconds": round(time.monotonic() - t0, 1)}
        scan.status = "done"
        scan.finished_at = datetime.now(timezone.utc)
        db.commit()
    except Exception as e:  # noqa: BLE001
        log.exception("bug scan %s failed", scan_id)
        db.rollback()
        scan = db.get(BugScan, scan_id)
        if scan:
            scan.status = "failed"
            scan.error = str(e)[:1000]
            scan.finished_at = datetime.now(timezone.utc)
            db.commit()
    finally:
        db.close()
