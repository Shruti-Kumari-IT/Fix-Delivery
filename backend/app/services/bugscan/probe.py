"""Dynamic bug probe, run INSIDE the Error Twin (no network, synthetic settings, resource limits).

1. Imports every application module: import-time crashes (missing names, bad config parsing) are bugs.
2. Finds FastAPI / Flask app objects and calls every route with simple inputs (ids 1, 0, -1, 999999, text,
   empty JSON body). A 5xx answer or an unhandled exception is a bug: a server must never crash on input,
   it must answer with a 4xx error instead. The traceback says where the crash happened.

Writes JSON to the path given as argv[1].
"""

FD_PROBE = r'''
import importlib, json, os, re, sys, time, traceback
from pathlib import Path

ROOT = Path(os.environ.get("FD_TWIN_DIR") or os.getcwd()).resolve()
SKIP = {".git", ".venv", "venv", "env", "node_modules", "__pycache__", ".deps", "_fd_twin", "build", "dist",
        "tests", "test", "migrations", ".twin_home", ".twin_tmp", ".fd_reports"}
OUT = {"imports": [], "apps": [], "crashes": [], "requests": 0, "seconds": 0}
START = time.monotonic()
BUDGET = float(os.environ.get("FD_PROBE_BUDGET", "90"))


def project_frames(tb):
    frames = []
    for fr in traceback.extract_tb(tb):
        try:
            rel = Path(fr.filename).resolve().relative_to(ROOT).as_posix()
        except ValueError:
            continue
        if rel.startswith(("_fd_twin", ".deps")):
            continue
        frames.append({"file": rel, "line": fr.lineno, "function": fr.name, "code": (fr.line or "")[:200]})
    return frames


def modules():
    out = []
    for p in sorted(ROOT.rglob("*.py")):
        rel = p.relative_to(ROOT)
        if any(part in SKIP or part.startswith(".") for part in rel.parts[:-1]):
            continue
        if p.name.startswith("test_") or p.name in ("conftest.py", "setup.py", "manage.py", "fd_probe.py"):
            continue
        parts = list(rel.with_suffix("").parts)
        if parts[-1] == "__init__":
            parts = parts[:-1]
        if not parts:
            continue
        # only importable as a package path if every parent folder is a package (or it is top level)
        ok = all((ROOT.joinpath(*parts[:i]) / "__init__.py").exists() for i in range(1, len(parts)))
        if ok:
            out.append(".".join(parts))
    return out


def find_apps(mod):
    apps = []
    for name, v in list(vars(mod).items()):
        t = type(v).__name__
        if t in ("FastAPI", "Flask", "Starlette") and type(v).__module__.split(".")[0] in ("fastapi", "flask", "starlette"):
            apps.append((name, v, t))
    return apps


VALUES = ["1", "0", "-1", "999999", "abc"]


PARAM = re.compile(r"\{[^}/]+\}|<[^>/]+>")


def fill(path, value):
    return PARAM.sub(value, path)


def urls(path):
    """Every test value in every parameter, the others set to 1 (so /orders/1/split/0 is tried too)."""
    n = len(PARAM.findall(path))
    if not n:
        return [path]
    out = []
    for v in VALUES:
        out.append(fill(path, v))
        if n > 1:
            for i in range(n):
                k = iter(range(n))
                out.append(PARAM.sub(lambda m: v if next(k) == i else "1", path))
    seen = set()
    return [u for u in out if not (u in seen or seen.add(u))]


def record_crash(kind, method, path, mod_name, attr, exc=None, status=None, body="", template=""):
    c = {"kind": kind, "method": method, "path": path, "module": mod_name, "app": attr, "status": status,
         "error": "", "frames": []}
    if exc is not None:
        c["error"] = (type(exc).__name__ + ": " + str(exc))[:400]
        c["frames"] = project_frames(exc.__traceback__)
        c["traceback"] = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))[-3000:]
    else:
        c["error"] = "HTTP %s: %s" % (status, (body or "")[:300])
    key = (method, template or path, re.sub(r"-?\d+", "N", c["error"][:80]))
    if key not in SEEN:
        SEEN.add(key)
        OUT["crashes"].append(c)


SEEN = set()


def probe_fastapi(app, mod_name, attr):
    from fastapi.testclient import TestClient
    client = TestClient(app, raise_server_exceptions=True)
    for r in getattr(app, "routes", []):
        methods = sorted(getattr(r, "methods", None) or [])
        path = getattr(r, "path", "")
        if not methods or path.startswith(("/docs", "/redoc", "/openapi")):
            continue
        for m in methods:
            if m in ("HEAD", "OPTIONS"):
                continue
            for url in urls(path):
                if time.monotonic() - START > BUDGET or OUT["requests"] > 400:
                    return
                OUT["requests"] += 1
                try:
                    kw = {"json": {}} if m in ("POST", "PUT", "PATCH") else {}
                    resp = client.request(m, url, **kw)
                    if resp.status_code >= 500:
                        record_crash("http", m, url, mod_name, attr, status=resp.status_code, body=resp.text, template=path)
                except Exception as e:
                    record_crash("exception", m, url, mod_name, attr, exc=e, template=path)


def probe_flask(app, mod_name, attr):
    app.testing = True
    client = app.test_client()
    for rule in app.url_map.iter_rules():
        if rule.endpoint == "static":
            continue
        for m in sorted((rule.methods or set()) - {"HEAD", "OPTIONS"}):
            for url in urls(rule.rule):
                if time.monotonic() - START > BUDGET or OUT["requests"] > 400:
                    return
                OUT["requests"] += 1
                try:
                    kw = {"json": {}} if m in ("POST", "PUT", "PATCH") else {}
                    resp = client.open(url, method=m, **kw)
                    if resp.status_code >= 500:
                        record_crash("http", m, url, mod_name, attr, status=resp.status_code, body=resp.get_data(as_text=True), template=rule.rule)
                except Exception as e:
                    record_crash("exception", m, url, mod_name, attr, exc=e, template=rule.rule)


def main():
    sys.path.insert(0, str(ROOT))
    os.chdir(str(ROOT))
    seen_apps = set()
    for name in modules():
        if time.monotonic() - START > BUDGET:
            break
        try:
            mod = importlib.import_module(name)
        except SystemExit:
            continue
        except Exception as e:
            OUT["imports"].append({"module": name, "error": (type(e).__name__ + ": " + str(e))[:400],
                                   "frames": project_frames(e.__traceback__),
                                   "traceback": "".join(traceback.format_exception(type(e), e, e.__traceback__))[-3000:]})
            continue
        for attr, app, kind in find_apps(mod):
            if id(app) in seen_apps:
                continue
            seen_apps.add(id(app))
            OUT["apps"].append({"module": name, "attr": attr, "kind": kind})
            try:
                (probe_flask if kind == "Flask" else probe_fastapi)(app, name, attr)
            except Exception as e:
                OUT["apps"][-1]["probe_error"] = (type(e).__name__ + ": " + str(e))[:300]
    OUT["seconds"] = round(time.monotonic() - START, 1)
    Path(sys.argv[1]).write_text(json.dumps(OUT), encoding="utf-8")


main()
'''
