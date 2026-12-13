"""Error Twin lifecycle: create -> prepare -> install deps -> synthetic data -> mocks -> run -> destroy."""
from __future__ import annotations

import ast
import json
import os
import re
import shutil
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from defusedxml import ElementTree as SafeET

from ...config import get_settings
from ...security import sign_record
from ..storage import copy_tree_filtered, iter_source_files, read_text
from .runners import BaseRunner, DockerRunner, RunResult
from .twin_files import FD_SEARCH, FD_TRACE, MOCKS, SITECUSTOMIZE

settings = get_settings()

EXTERNAL_DEPS = {
    "requests": ("HTTP client / third-party API", "Canned HTTP responses (requests)"),
    "httpx": ("HTTP client / third-party API", "Canned HTTP responses (httpx transport)"),
    "urllib.request": ("HTTP client", "Blocked by twin network guard"),
    "smtplib": ("Email (SMTP)", "In-memory fake SMTP server"),
    "sendgrid": ("Email API", "Network blocked; calls fail closed"),
    "stripe": ("Payment API", "Network blocked; use requests-level mock"),
    "razorpay": ("Payment API (UPI)", "Network blocked; use requests-level mock"),
    "psycopg2": ("External PostgreSQL database", "Replaced by throwaway SQLite via DATABASE_URL"),
    "psycopg": ("External PostgreSQL database", "Replaced by throwaway SQLite via DATABASE_URL"),
    "pymysql": ("External MySQL database", "Replaced by throwaway SQLite via DATABASE_URL"),
    "sqlite3": ("Local SQLite database", "Throwaway database file inside the twin"),
    "sqlalchemy": ("Database ORM", "Pointed at throwaway SQLite via DATABASE_URL"),
    "redis": ("Redis cache", "Network blocked; no production cache reachable"),
    "boto3": ("AWS services", "Network blocked; dummy credentials only"),
    "jwt": ("Token / third-party auth", "Dummy signing secrets"),
    "authlib": ("OAuth / third-party auth", "Network blocked; dummy client secrets"),
    "firebase_admin": ("Firebase", "Network blocked; dummy credentials"),
}
ENV_RE = re.compile(r"""(?:os\.environ\.get|os\.getenv|os\.environ\[)\(?\s*["']([A-Z][A-Z0-9_]{1,60})["']""")
# os.environ.get("X", default) / os.getenv("X", default): the program works without X, so the twin leaves
# it unset and the program's own default is used (a made-up value could break int()/bool() parsing).
ENV_DEFAULT_RE = re.compile(r"""(?:os\.environ\.get|os\.getenv)\(\s*["']([A-Z][A-Z0-9_]{1,60})["']\s*,""")
ALWAYS_SYNTHETIC = re.compile(r"(DATABASE_URL|DB_URL|SQLALCHEMY_DATABASE_URI|KEY|TOKEN|SECRET|PASSWORD|PASS|CREDENTIALS?)$")
DEFAULT_TEST_TIMEOUT_ARGS = ["-p", "no:cacheprovider", "-q", "--no-header", "-rA"]


@dataclass
class PytestRun:
    outcome: str  # passed|failed|error|no_tests
    exit_code: int
    total: int
    passed: int
    failed: int
    errors: int
    skipped: int
    duration: float
    tests: list[dict]
    log: str
    executed: bool = True
    timed_out: bool = False

    def summary(self) -> dict:
        return {"outcome": self.outcome, "total": self.total, "passed": self.passed, "failed": self.failed,
                "errors": self.errors, "skipped": self.skipped}


@dataclass
class Twin:
    twin_id: str
    workspace: Path
    runner: BaseRunner
    mocks: list[dict] = field(default_factory=list)
    synthetic_env: dict[str, str] = field(default_factory=dict)
    files_copied: int = 0
    files_excluded: list[str] = field(default_factory=list)
    expires_at: datetime | None = None
    test_dir: str = ""

    # ---------------------------------------------------------------- execution
    def run_pytest(self, targets: list[str], ignore: list[str] | None = None, label: str = "run",
                   timeout: int | None = None) -> PytestRun:
        report = f".fd_reports/{label}-{uuid.uuid4().hex[:6]}.xml"
        (self.workspace / ".fd_reports").mkdir(exist_ok=True)
        _make_writable(self.workspace / ".fd_reports")
        args = ["{python}", "-m", "pytest", *targets, *DEFAULT_TEST_TIMEOUT_ARGS, f"--junitxml={report}"]
        for ig in ignore or []:
            args.append(f"--ignore={ig}")
        res = self.runner.run(self.workspace, args, self.synthetic_env, timeout or settings.twin_timeout_seconds)
        return _parse_pytest(res, self.workspace / report)

    def run_traced(self, targets: list[str], ignore: list[str] | None = None) -> tuple[PytestRun, dict]:
        """Run tests with the spectrum tracer: which application lines each test executed, and its outcome."""
        tag = uuid.uuid4().hex[:6]
        trace_rel = f".fd_reports/trace-{tag}.json"
        report = f".fd_reports/localize-{tag}.xml"
        (self.workspace / ".fd_reports").mkdir(exist_ok=True)
        _make_writable(self.workspace / ".fd_reports")
        args = ["{python}", "-m", "pytest", *targets, *DEFAULT_TEST_TIMEOUT_ARGS, "-p", "fd_trace", f"--junitxml={report}"]
        for ig in ignore or []:
            args.append(f"--ignore={ig}")
        env = dict(self.synthetic_env, FD_TRACE_OUT=trace_rel)
        res = self.runner.run(self.workspace, args, env, settings.twin_timeout_seconds)
        run = _parse_pytest(res, self.workspace / report)
        trace: dict = {"tests": []}
        tp = self.workspace / trace_rel
        if tp.exists() and tp.stat().st_size < 20_000_000:
            try:
                trace = json.loads(tp.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                trace = {"tests": []}
        return run, trace

    def run_batch(self, candidates: list[tuple[int, str, str]], repro: list[str], regression: list[str],
                  ignore: list[str], timeout: int, reg_timeout: int, budget: int) -> list[dict]:
        """Test several candidate fixes in one twin run.

        candidates: (id, relative file, full new source). Returns, per tested candidate,
        {"id", "repro": PytestRun, "regression": PytestRun | None}. Original files are always restored.
        """
        tag = uuid.uuid4().hex[:6]
        cdir = self.workspace / ".fd_reports" / f"cands-{tag}"
        cdir.mkdir(parents=True, exist_ok=True)
        _make_writable(cdir)
        items = []
        for cid, rel, text in candidates:
            src = cdir / f"{cid}.txt"
            src.write_text(text, encoding="utf-8")
            items.append({"id": cid, "file": rel, "source": src.relative_to(self.workspace).as_posix()})
        out_rel = f".fd_reports/search-{tag}.json"
        spec_rel = f".fd_reports/search-{tag}-spec.json"
        workers = max(1, int(settings.search_workers))
        (self.workspace / spec_rel).write_text(json.dumps({
            "candidates": items, "repro": repro, "regression": regression, "ignore": ignore, "timeout": timeout,
            "reg_timeout": reg_timeout, "budget": budget, "out": out_rel, "workers": workers}), encoding="utf-8")
        total = budget + timeout + reg_timeout + 30
        args = ["{python}", "_fd_twin/fd_search.py", spec_rel]
        if isinstance(self.runner, DockerRunner):
            self.runner.run(self.workspace, args, self.synthetic_env, total, tmp_size="384m",
                            cpus=str(max(float(settings.twin_cpu_limit), float(workers))),
                            memory=f"{256 + 256 * workers}m")
        else:
            self.runner.run(self.workspace, args, self.synthetic_env, total)
        results: list[dict] = []
        try:
            raw = json.loads((self.workspace / out_rel).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            raw = []
        for e in raw:
            row = {"id": e["id"], "repro": None, "regression": None}
            for key in ("repro", "regression"):
                r = e.get(key)
                if r:
                    res = RunResult(exit_code=r["exit_code"], stdout=r["stdout"], duration=r["duration"],
                                    timed_out=r["timed_out"])
                    row[key] = _parse_pytest(res, self.workspace / r["report"])
            results.append(row)
        return results

    def install_packages(self, specs: list[str], no_deps: bool = False) -> RunResult:
        """Install approved packages into the twin's private .deps folder (wheels only: no setup.py execution)."""
        deps = self.workspace / ".deps"
        if deps.exists():
            shutil.rmtree(deps)
        deps.mkdir()
        _make_writable(deps)
        args = ["{python}", "-m", "pip", "install", "--disable-pip-version-check", "--no-input", "--no-cache-dir",
                "--only-binary=:all:", "--target", ".deps", "--quiet"]
        if no_deps:
            args.append("--no-deps")
        args += specs
        env = {k: v for k, v in self.synthetic_env.items() if k != "FD_TWIN"}  # pip needs real network
        env["FD_TWIN"] = "0"
        # Package cache: public packages only, saved right after pip finishes and before any customer code runs,
        # so the next twin with the same requirements copies them instead of downloading again (~1 minute saved).
        import hashlib
        import time as _time

        key = hashlib.sha256(json.dumps([sorted(specs), no_deps, settings.twin_image, self.runner.name]).encode()).hexdigest()[:24]
        cache = Path(settings.storage_dir) / "depcache" / key
        if (cache / ".complete").exists():
            t0 = _time.monotonic()
            shutil.rmtree(deps, ignore_errors=True)
            shutil.copytree(cache, deps, ignore=shutil.ignore_patterns(".complete"))
            _make_writable(deps)
            return RunResult(exit_code=0, stdout=f"Installed from the package cache ({key}).",
                             duration=_time.monotonic() - t0)
        res = self.runner.run(self.workspace, args, env, max(settings.twin_timeout_seconds, 240), network=True)
        if res.exit_code == 0:
            try:
                tmp = cache.with_name(key + f".tmp{uuid.uuid4().hex[:6]}")
                shutil.copytree(deps, tmp)
                (tmp / ".complete").write_text(datetime.now(timezone.utc).isoformat(), encoding="utf-8")
                if not cache.exists():
                    tmp.rename(cache)
                else:
                    shutil.rmtree(tmp, ignore_errors=True)
                _prune_depcache(cache.parent)
            except OSError:
                pass
        return res

    def mock_calls(self) -> list[dict]:
        p = self.workspace / "mock_calls.jsonl"
        if not p.exists():
            return []
        out = []
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines()[-200:]:
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return out

    def read(self, rel: str) -> str:
        return (self.workspace / rel).read_text(encoding="utf-8", errors="replace")

    # ---------------------------------------------------------------- teardown
    def destroy(self, job_id: str) -> dict:
        self.runner.destroy(self.twin_id)
        file_count = sum(1 for _ in self.workspace.rglob("*")) if self.workspace.exists() else 0
        shutil.rmtree(self.workspace.parent, ignore_errors=True)
        destroyed = not self.workspace.exists()
        record = {
            "twin_id": self.twin_id,
            "job_id": job_id,
            "runner": self.runner.name,
            "files_removed": file_count,
            "workspace_removed": destroyed,
            "destroyed_at": datetime.now(timezone.utc).isoformat(),
        }
        record["signature"] = sign_record(record)
        return record


def _prune_depcache(root: Path, keep: int = 20) -> None:
    entries = sorted((p for p in root.iterdir() if p.is_dir() and (p / ".complete").exists()),
                     key=lambda p: p.stat().st_mtime, reverse=True)
    for old in entries[keep:]:
        shutil.rmtree(old, ignore_errors=True)


def _make_writable(p: Path) -> None:
    try:
        os.chmod(p, 0o777)
    except OSError:
        pass


def detect_external_dependencies(root: Path) -> tuple[list[dict], set[str]]:
    found: dict[str, set[str]] = {}
    env_keys: set[str] = set()
    for f in iter_source_files(root, {".py"}):
        if "_fd_twin" in f.relative_to(root).parts:
            continue  # the twin's own bootstrap files are not customer code
        src = read_text(f)
        all_refs = ENV_RE.findall(src)
        with_default = ENV_DEFAULT_RE.findall(src)
        for k in set(all_refs):
            if all_refs.count(k) > with_default.count(k) or ALWAYS_SYNTHETIC.search(k):
                env_keys.add(k)
        try:
            tree = ast.parse(src)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            mods = []
            if isinstance(node, ast.Import):
                mods = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                mods = [node.module]
            for m in mods:
                for key in EXTERNAL_DEPS:
                    if m == key or m.startswith(key + "."):
                        found.setdefault(key, set()).add(f.relative_to(root).as_posix())
    mocks = [
        {"dependency": k, "kind": EXTERNAL_DEPS[k][0], "replacement": EXTERNAL_DEPS[k][1], "used_in": sorted(v)}
        for k, v in sorted(found.items())
    ]
    return mocks, env_keys


def synthetic_env_for(keys: set[str], workspace_label: str) -> dict[str, str]:
    env: dict[str, str] = {"FD_TWIN": "1", "APP_ENV": "twin", "ENVIRONMENT": "twin"}
    for k in sorted(keys):
        if k in ("PATH", "HOME", "PYTHONPATH") or k.startswith("FD_"):
            continue
        if k.endswith("DATABASE_URL") or k in ("DB_URL", "SQLALCHEMY_DATABASE_URI"):
            env[k] = "sqlite:///.twin_tmp/twin.db"
        elif re.search(r"(KEY|TOKEN|SECRET|PASSWORD|PASS|CREDENTIALS?)$", k):
            env[k] = f"twin-dummy-{k.lower()}"
        elif k.endswith("_URL") or k.endswith("_ENDPOINT"):
            env[k] = f"http://mock.{k.lower().replace('_', '-')}.twin.invalid"
        elif k.endswith("_HOST"):
            env[k] = f"mock.{k.lower().replace('_', '-')}.twin.invalid"
        elif k.endswith("_PORT"):
            env[k] = "0"
        else:
            env[k] = "twin-synthetic"
    return env


def create_twin(project_root: Path, runner: BaseRunner, twin_id: str | None = None) -> Twin:
    twin_id = twin_id or "TW-" + uuid.uuid4().hex[:10].upper()
    if isinstance(runner, DockerRunner):
        runner.twin_id = twin_id
    base = Path(settings.storage_dir) / "twins" / twin_id
    ws = base / "workspace"
    ws.mkdir(parents=True)
    # 1. Copy only application code: VCS, virtualenvs, caches and secret files are excluded.
    stats = copy_tree_filtered(project_root, ws)
    # 2. Inject the twin bootstrap: network guard + external service mocks.
    tw = ws / "_fd_twin"
    tw.mkdir()
    (tw / "sitecustomize.py").write_text(SITECUSTOMIZE, encoding="utf-8")
    (tw / "fd_twin_mocks.py").write_text(MOCKS, encoding="utf-8")
    (tw / "fd_trace.py").write_text(FD_TRACE, encoding="utf-8")
    (tw / "fd_search.py").write_text(FD_SEARCH, encoding="utf-8")
    for d in (".twin_home", ".twin_tmp", ".deps", ".fd_reports"):
        (ws / d).mkdir(exist_ok=True)
    # 3. Synthetic configuration: never production credentials.
    mocks, env_keys = detect_external_dependencies(ws)
    env = synthetic_env_for(env_keys, twin_id)
    test_dir = next((d for d in ("tests", "test") if (ws / d).is_dir()), "")
    if isinstance(runner, DockerRunner):
        for p in [ws, *[p for p in ws.rglob("*") if p.is_dir()]]:
            _make_writable(p)
    manifest = {
        "twin_id": twin_id, "runner": runner.name, "isolation": runner.isolation, "mocks": mocks,
        "synthetic_env_keys": sorted(env), "created_at": datetime.now(timezone.utc).isoformat(),
    }
    (ws / "_fd_twin" / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return Twin(
        twin_id=twin_id, workspace=ws, runner=runner, mocks=mocks, synthetic_env=env,
        files_copied=stats["copied"], files_excluded=stats["excluded"],
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=settings.twin_ttl_minutes), test_dir=test_dir,
    )


def _parse_pytest(res: RunResult, report: Path) -> PytestRun:
    tests: list[dict] = []
    totals = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
    duration = res.duration
    if report.exists() and report.stat().st_size < 5_000_000:
        try:
            root = SafeET.parse(str(report)).getroot()
            suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
            for s in suites:
                for k in totals:
                    totals[k] += int(s.get(k, 0) or 0)
                for case in s.iter("testcase"):
                    outcome, message = "passed", ""
                    for tag in ("failure", "error", "skipped"):
                        el = case.find(tag)
                        if el is not None:
                            outcome = {"failure": "failed", "error": "error", "skipped": "skipped"}[tag]
                            message = (el.get("message") or "")[:500]
                            break
                    tests.append({
                        "name": case.get("name", ""), "classname": case.get("classname", ""),
                        "outcome": outcome, "time": float(case.get("time", 0) or 0), "message": message,
                    })
        except Exception:  # malformed report -> treated as not executed
            tests = []
    passed = sum(1 for t in tests if t["outcome"] == "passed")
    failed = sum(1 for t in tests if t["outcome"] == "failed")
    errors = sum(1 for t in tests if t["outcome"] == "error")
    skipped = sum(1 for t in tests if t["outcome"] == "skipped")
    executed = bool(tests)
    if res.timed_out:
        outcome = "error"
    elif not executed:
        outcome = "error" if res.exit_code not in (5,) else "no_tests"
        # pytest exit 2 = collection/usage error, 4 = internal; count as error with zero tests
        if res.exit_code in (2, 3, 4) or "Error" in res.stdout:
            errors = max(errors, 1)
    elif errors:
        outcome = "error"
    elif failed:
        outcome = "failed"
    else:
        outcome = "passed"
    return PytestRun(
        outcome=outcome, exit_code=res.exit_code, total=len(tests), passed=passed, failed=failed,
        errors=errors, skipped=skipped, duration=round(duration, 2), tests=tests, log=res.stdout,
        executed=executed, timed_out=res.timed_out,
    )
