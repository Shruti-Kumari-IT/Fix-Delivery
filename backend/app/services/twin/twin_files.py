"""Files injected into every Error Twin: a network guard and mocks for external services.

They live in `_fd_twin/` inside the twin workspace, which is placed first on PYTHONPATH so that
Python's `site` module imports `sitecustomize` automatically when any interpreter starts in the twin.
"""

SITECUSTOMIZE = r'''
"""Fix Delivery Error Twin bootstrap (auto-imported by Python's site module)."""
import os
import socket

if os.environ.get("FD_TWIN") == "1":
    _LOCAL = {"127.0.0.1", "localhost", "::1", "testserver"}
    _orig_connect = socket.socket.connect
    _orig_create = socket.create_connection
    _orig_getaddrinfo = socket.getaddrinfo

    class TwinNetworkBlocked(ConnectionRefusedError):
        pass

    def _host(address):
        return address[0] if isinstance(address, tuple) else None

    def _guard_connect(self, address):
        h = _host(address)
        if h is not None and h not in _LOCAL:
            raise TwinNetworkBlocked(f"[Error Twin] outbound network is disabled (attempted {address!r})")
        return _orig_connect(self, address)

    def _guard_create(address, *a, **k):
        if _host(address) not in _LOCAL:
            raise TwinNetworkBlocked(f"[Error Twin] outbound network is disabled (attempted {address!r})")
        return _orig_create(address, *a, **k)

    def _guard_getaddrinfo(host, *a, **k):
        if host not in _LOCAL and host is not None:
            raise TwinNetworkBlocked(f"[Error Twin] DNS lookups are disabled (attempted {host!r})")
        return _orig_getaddrinfo(host, *a, **k)

    socket.socket.connect = _guard_connect
    socket.create_connection = _guard_create
    socket.getaddrinfo = _guard_getaddrinfo

    try:
        import fd_twin_mocks
        fd_twin_mocks.install()
    except Exception as exc:  # never break the interpreter because of a mock
        print(f"[Error Twin] mock installation warning: {exc}")
'''

MOCKS = r'''
"""Mock implementations of external services for Error Twins.

HTTP calls made with `requests` or `httpx` to non-local hosts are answered by canned responses,
SMTP is replaced by an in-memory fake, and every interaction is recorded to mock_calls.jsonl.
Nothing ever leaves the twin.
"""
import json
import os
import time
import uuid

LOG = os.path.join(os.environ.get("FD_TWIN_DIR", "."), "mock_calls.jsonl")


def _record(kind, target, detail):
    try:
        with open(LOG, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": time.time(), "kind": kind, "target": target, "detail": detail}) + "\n")
    except OSError:
        pass


def _canned(method, url):
    u = url.lower()
    if any(k in u for k in ("pay", "charge", "upi", "razorpay", "stripe", "checkout")):
        return 200, {"id": "ch_twin_" + uuid.uuid4().hex[:10], "status": "succeeded", "mock": True}
    if any(k in u for k in ("auth", "token", "oauth", "login")):
        return 200, {"access_token": "twin-dummy-token", "token_type": "bearer", "expires_in": 600, "mock": True}
    if any(k in u for k in ("mail", "sms", "notify", "message")):
        return 202, {"queued": True, "mock": True}
    return 200, {"ok": True, "mock": True}


def _is_local(url):
    return any(h in url for h in ("://127.0.0.1", "://localhost", "://testserver", "://[::1]"))


def _patch_requests():
    try:
        import requests
        from requests.models import Response
    except Exception:
        return
    orig = requests.sessions.Session.request

    def fake_request(self, method, url, *args, **kwargs):
        if _is_local(str(url)):
            return orig(self, method, url, *args, **kwargs)
        status, body = _canned(method, str(url))
        _record("http", f"{method.upper()} {url}", {"json": kwargs.get("json"), "status": status, "client": "requests"})
        r = Response()
        r.status_code = status
        r._content = json.dumps(body).encode()
        r.headers["Content-Type"] = "application/json"
        r.url = str(url)
        r.encoding = "utf-8"
        return r

    requests.sessions.Session.request = fake_request


def _patch_httpx():
    try:
        import httpx
    except Exception:
        return

    def fake_handle(self, request):
        url = str(request.url)
        status, body = _canned(request.method, url)
        _record("http", f"{request.method} {url}", {"status": status, "client": "httpx"})
        return httpx.Response(status, json=body, request=request)

    async def fake_handle_async(self, request):
        return fake_handle(self, request)

    # Only the real network transports are replaced; in-process test transports keep working.
    httpx.HTTPTransport.handle_request = fake_handle
    httpx.AsyncHTTPTransport.handle_async_request = fake_handle_async


class FakeSMTP:
    def __init__(self, host="", port=0, *a, **k):
        self.host, self.port = host, port
        _record("smtp", f"{host}:{port}", {"event": "connect"})

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self, *a, **k):
        return (220, b"ok")

    def login(self, *a, **k):
        return (235, b"ok")

    def ehlo(self, *a, **k):
        return (250, b"ok")

    def send_message(self, msg, *a, **k):
        _record("smtp", f"{self.host}:{self.port}", {"to": str(msg.get("To")), "subject": str(msg.get("Subject"))})
        return {}

    def sendmail(self, from_addr, to_addrs, msg, *a, **k):
        _record("smtp", f"{self.host}:{self.port}", {"to": str(to_addrs)})
        return {}

    def quit(self):
        return (221, b"bye")

    close = quit


def _patch_smtp():
    import smtplib

    smtplib.SMTP = FakeSMTP
    smtplib.SMTP_SSL = FakeSMTP


def install():
    _patch_requests()
    _patch_httpx()
    _patch_smtp()
'''

# ---------------------------------------------------------------------------------------------------------
# Line-spectrum tracer used by Bug Region Isolation (fault localization). Loaded with `-p fd_trace`.
# Records, for every test, which lines of the CUSTOMER'S application code were executed and whether the
# test passed or failed. Standard library only, so it works inside the offline twin.
FD_TRACE = r'''
"""Fix Delivery spectrum tracer: per-test executed lines of application code (no third-party deps)."""
import json
import os
import sys
import threading

_ROOT = os.path.realpath(os.getcwd())
_SKIP_TOP = {"_fd_twin", ".deps", ".twin_home", ".twin_tmp", ".fd_reports", "venv", ".venv", "site-packages"}
_cache = {}
_current = None
_results = []
_outcome = {}


def _app_file(filename):
    """Return the project-relative path of an application source file, or False for tests/libraries."""
    hit = _cache.get(filename)
    if hit is not None:
        return hit
    rel = False
    try:
        real = os.path.realpath(filename)
        if real.endswith(".py") and real.startswith(_ROOT + os.sep):
            r = os.path.relpath(real, _ROOT).replace(os.sep, "/")
            parts = r.split("/")
            base = parts[-1]
            is_test = (base.startswith("test_") or base.endswith("_test.py") or base == "conftest.py"
                       or any(p in ("tests", "test") for p in parts[:-1]))
            if parts[0] not in _SKIP_TOP and not is_test:
                rel = r
    except Exception:
        rel = False
    _cache[filename] = rel
    return rel


_CO_NEWLOCALS = 0x2  # set for function bodies; unset for module and class bodies (import-time code)


def _global_trace(frame, event, arg):
    if _current is None or not (frame.f_code.co_flags & _CO_NEWLOCALS):
        return None  # import-time lines run once per session and say nothing about a single test
    rel = _app_file(frame.f_code.co_filename)
    if not rel:
        return None
    lines = _current.setdefault(rel, set())

    def _local(fr, ev, a):
        if ev == "line":
            lines.add(fr.f_lineno)
        return _local
    return _local


try:
    import pytest
except ImportError:  # pragma: no cover
    pytest = None

if pytest is not None:
    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_protocol(item, nextitem):
        global _current
        _current = {}
        _outcome[item.nodeid] = "passed"
        sys.settrace(_global_trace)
        threading.settrace(_global_trace)
        try:
            yield
        finally:
            sys.settrace(None)
            threading.settrace(None)
            _results.append({"test": item.nodeid, "outcome": _outcome.get(item.nodeid, "passed"),
                             "lines": {f: sorted(v) for f, v in _current.items()}})
            _current = None

    def pytest_runtest_logreport(report):
        if report.failed:
            _outcome[report.nodeid] = "failed"
        elif report.skipped and _outcome.get(report.nodeid) != "failed":
            _outcome[report.nodeid] = "skipped"

    def pytest_sessionfinish(session, exitstatus):
        out = os.environ.get("FD_TRACE_OUT")
        if not out:
            return
        try:
            with open(out, "w", encoding="utf-8") as fh:
                json.dump({"version": 1, "tests": _results}, fh)
        except OSError:
            pass
'''


# Batch evaluator for the built-in repair engine: tests many candidate fixes in ONE twin run (one container
# start instead of one per candidate). For each candidate it swaps the file in, runs the reproduction test,
# runs the regression suite only if the reproduction passes, and always restores the original file.
FD_SEARCH = r'''
import json, os, shutil, subprocess, sys, tempfile, threading, time
from pathlib import Path

ROOT = Path(os.environ.get("FD_TWIN_DIR") or os.getcwd()).resolve()
ARGS = ["-p", "no:cacheprovider", "-q", "--no-header", "-rA"]
SKIP = shutil.ignore_patterns(".deps", ".fd_reports", ".twin_tmp", ".twin_home", "__pycache__", ".git")


def _local_deps():
    # Copy installed dependencies to the container's own memory once: importing them from a host folder
    # (Docker Desktop on Windows/macOS) is slow, and every candidate starts a fresh Python process.
    deps = ROOT / ".deps"
    target = Path("/tmp/fd-deps")
    if os.name == "nt" or not deps.is_dir() or not Path("/tmp").is_dir() or target.exists():
        return str(target) if target.exists() else None
    try:
        size = sum(f.stat().st_size for f in deps.rglob("*") if f.is_file())
        if size > 150_000_000:
            return None
        shutil.copytree(deps, target)
        return str(target)
    except Exception:
        return None


def _workspace(i, local_deps):
    # Each worker tests candidates in its own copy of the project, outside the shared host folder.
    base = Path("/tmp") if os.name != "nt" and Path("/tmp").is_dir() else ROOT / ".twin_tmp"
    work = Path(tempfile.mkdtemp(prefix="fd-ws%d-" % i, dir=str(base)))
    shutil.copytree(ROOT, work / "p", ignore=SKIP)
    ws = work / "p"
    (ws / ".fd_reports").mkdir(exist_ok=True)
    parts = []
    for p in os.environ.get("PYTHONPATH", "").split(os.pathsep):
        if not p:
            continue
        rp = Path(p).resolve()
        if rp == ROOT:
            parts.append(str(ws))
        elif rp == (ROOT / ".deps").resolve() and local_deps:
            parts.append(local_deps)
        else:
            parts.append(p)
    if str(ws) not in parts:
        parts.append(str(ws))
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(parts))
    return ws, env


def _write(path, text):
    tmp = path.with_name(path.name + ".fdtmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _pytest(ws, env, targets, report, timeout):
    t0 = time.monotonic()
    out = {"report": report, "timed_out": False}
    try:
        r = subprocess.run([sys.executable, "-m", "pytest", *targets, *ARGS, "--junitxml=" + str(ws / report)],
                           cwd=str(ws), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
        out.update(exit_code=r.returncode, stdout=r.stdout.decode("utf-8", "replace")[-4000:])
    except subprocess.TimeoutExpired:
        out.update(exit_code=-9, stdout="timed out", timed_out=True)
    out["duration"] = round(time.monotonic() - t0, 2)
    try:  # the host reads the JUnit report from the shared folder
        shutil.copyfile(ws / report, ROOT / report)
    except OSError:
        pass
    return out


def main():
    spec = json.loads((ROOT / sys.argv[1]).read_text(encoding="utf-8"))
    local_deps = _local_deps()
    workers = max(1, min(int(spec.get("workers", 1)), len(spec["candidates"]) or 1))
    queue = list(spec["candidates"])
    results = {}
    lock = threading.Lock()
    start = time.monotonic()

    def worker(i):
        ws, env = _workspace(i, local_deps)
        while True:
            with lock:
                if not queue or time.monotonic() - start > spec["budget"]:
                    return
                c = queue.pop(0)
            target = ws / c["file"]
            original = target.read_text(encoding="utf-8")
            entry = {"id": c["id"]}
            try:
                _write(target, (ROOT / c["source"]).read_text(encoding="utf-8"))
                entry["repro"] = _pytest(ws, env, spec["repro"], ".fd_reports/s%d.xml" % c["id"], spec["timeout"])
                if entry["repro"]["exit_code"] == 0:
                    reg = spec["regression"] + ["--ignore=" + x for x in spec["ignore"]]
                    entry["regression"] = _pytest(ws, env, reg, ".fd_reports/s%d-reg.xml" % c["id"], spec["reg_timeout"])
            finally:
                _write(target, original)
            with lock:
                results[c["id"]] = entry
                ordered = [results[x["id"]] for x in spec["candidates"] if x["id"] in results]
                (ROOT / spec["out"]).write_text(json.dumps(ordered), encoding="utf-8")

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(workers)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()


main()
'''
