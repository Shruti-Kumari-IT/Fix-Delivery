"""Static security scanning. Nothing here imports or executes the scanned code.

Tools: built-in secret / dangerous-pattern / insecure-config rules, built-in advisory snapshot,
plus Bandit, pip-audit and Semgrep when they are installed. Tools that are not available are
reported as such rather than silently skipped.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

from ..storage import iter_source_files, read_text
from .advisories import PYTHON_EOL, SNAPSHOT_DATE, parse_version, vulnerabilities_for

SECRET_RULES = [
    ("aws_access_key", r"AKIA[0-9A-Z]{16}", "critical"),
    ("private_key", r"-----BEGIN (RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----", "critical"),
    ("github_token", r"\bgh[pousr]_[A-Za-z0-9]{30,}\b", "critical"),
    ("stripe_live_key", r"\b[sr]k_live_[A-Za-z0-9]{16,}\b", "critical"),
    ("anthropic_key", r"\bsk-ant-[A-Za-z0-9_\-]{20,}", "critical"),
    ("slack_token", r"\bxox[baprs]-[A-Za-z0-9-]{10,}", "high"),
    ("generic_secret", r"""(?i)\b(api[_-]?key|secret|password|passwd|token)\b\s*[:=]\s*["'][^"'\s]{12,}["']""", "high"),
]
DANGEROUS_RULES = [
    ("eval_exec", r"(?<![\w.])(eval|exec)\s*\(", "high", "Dynamic code execution"),
    ("shell_true", r"subprocess\.\w+\([^)]*shell\s*=\s*True", "high", "Shell command with shell=True"),
    ("os_system", r"\bos\.system\s*\(", "high", "os.system call"),
    ("pickle_load", r"\bpickle\.loads?\s*\(", "medium", "Unsafe deserialisation with pickle"),
    ("yaml_load", r"\byaml\.load\s*\((?![^)]*Loader\s*=\s*yaml\.SafeLoader)", "medium", "yaml.load without SafeLoader"),
    ("sql_format", r"""execute\(\s*f["']|execute\([^)]*%\s*\(|execute\([^)]*\.format\(""", "high", "SQL built with string formatting"),
    ("weak_hash", r"\bhashlib\.(md5|sha1)\s*\(", "low", "Weak hash function"),
]
CONFIG_RULES = [
    ("debug_enabled", r"^\s*DEBUG\s*=\s*True", "medium", "Debug mode enabled"),
    ("allowed_hosts_any", r"ALLOWED_HOSTS\s*=\s*\[\s*[\"']\*[\"']", "medium", "Allows any Host header"),
    ("tls_verify_off", r"verify\s*=\s*False", "high", "TLS certificate verification disabled"),
    ("cors_any", r"allow_origins\s*=\s*\[\s*[\"']\*[\"']", "medium", "CORS allows any origin"),
    ("flask_debug", r"app\.run\([^)]*debug\s*=\s*True", "medium", "Flask debug server enabled"),
    ("bind_all", r"host\s*=\s*[\"']0\.0\.0\.0[\"']", "low", "Server binds to all interfaces"),
]
SEV_ORDER = {"critical": 4, "high": 3, "medium": 2, "low": 1, "info": 0}
REQ_RE = re.compile(r"^\s*([A-Za-z0-9_.\-]+)\s*(?:\[[^\]]*\])?\s*(==|>=|~=|<=|>|<)?\s*([0-9][0-9A-Za-z.\-]*)?")


def parse_requirements(root: Path) -> list[dict]:
    pkgs = []
    for name in ("requirements.txt", "requirements-prod.txt", "requirements/base.txt"):
        f = root / name
        if not f.exists():
            continue
        for lineno, line in enumerate(read_text(f).splitlines(), 1):
            line = line.split("#", 1)[0].strip()
            if not line or line.startswith(("-", "git+", "http")):
                continue
            m = REQ_RE.match(line)
            if m:
                pkgs.append({"name": m.group(1).lower(), "op": m.group(2) or "", "version": m.group(3) or "",
                             "file": name, "line": lineno, "pinned": m.group(2) == "=="})
    return pkgs


def _python_runtime(root: Path) -> str | None:
    for fname, rx in (("runtime.txt", r"python-(\d+\.\d+)"), (".python-version", r"^(\d+\.\d+)"),
                      ("Dockerfile", r"FROM\s+python:(\d+\.\d+)"), ("pyproject.toml", r"requires-python\s*=\s*\"[>=~^]*(\d+\.\d+)")):
        f = root / fname
        if f.exists():
            m = re.search(rx, read_text(f), re.M)
            if m:
                return m.group(1)
    return None


def _add(findings, **kw):
    kw.setdefault("severity", "medium")
    findings.append(kw)


def scan_project(root: Path, run_external_tools: bool = True) -> dict:
    findings: list[dict] = []
    tools_run = ["fixdelivery-secrets", "fixdelivery-patterns", "fixdelivery-config", f"advisory-snapshot-{SNAPSHOT_DATE}"]
    tools_unavailable: list[dict] = []

    for f in iter_source_files(root):
        rel = f.relative_to(root).as_posix()
        if f.suffix.lower() not in {".py", ".txt", ".cfg", ".ini", ".toml", ".yaml", ".yml", ".json", ".env", ""}:
            continue
        lines = read_text(f).splitlines()
        for i, line in enumerate(lines, 1):
            for rule, rx, sev in SECRET_RULES:
                if re.search(rx, line):
                    masked = re.sub(r"([\"'])([^\"']{4})[^\"']+([\"'])", r"\1\2****\3", line.strip())[:140]
                    _add(findings, category="hardcoded_secret", rule=rule, severity=sev, file=rel, line=i,
                         title="Hardcoded credential", detail=masked, tool="fixdelivery-secrets",
                         recommendation="Move the value to an environment variable / secret manager and rotate it.")
                    break
            if f.suffix == ".py":
                for rule, rx, sev, title in DANGEROUS_RULES:
                    if re.search(rx, line):
                        _add(findings, category="dangerous_code", rule=rule, severity=sev, file=rel, line=i,
                             title=title, detail=line.strip()[:140], tool="fixdelivery-patterns",
                             recommendation="Review and replace with a safe alternative.")
                for rule, rx, sev, title in CONFIG_RULES:
                    if re.search(rx, line):
                        _add(findings, category="insecure_config", rule=rule, severity=sev, file=rel, line=i,
                             title=title, detail=line.strip()[:140], tool="fixdelivery-config",
                             recommendation="Disable in production configuration.")

    # Dependencies
    deps = parse_requirements(root)
    upgrades: list[dict] = []
    for d in deps:
        if not d["version"]:
            continue
        if not d["pinned"]:
            _add(findings, category="outdated_package", rule="unpinned", severity="low", file=d["file"], line=d["line"],
                 title=f"{d['name']} is not pinned to an exact version",
                 detail=f"{d['name']}{d['op']}{d['version']}", tool="fixdelivery-config",
                 recommendation="Pin exact versions (and hashes) for reproducible, auditable builds.")
            continue
        vulns = vulnerabilities_for(d["name"], d["version"])
        for v in vulns:
            _add(findings, category="vulnerable_dependency", rule=v["id"], severity=v["severity"], file=d["file"],
                 line=d["line"], title=f"{d['name']} {d['version']}: {v['id']}", detail=v["summary"],
                 tool=f"advisory-snapshot-{SNAPSHOT_DATE}", package=d["name"], installed=d["version"],
                 fixed_in=v["fixed_in"], recommendation=f"Upgrade {d['name']} to {v['fixed_in']} or later.")
        if vulns:
            target = max((v["fixed_in"] for v in vulns), key=parse_version)
            upgrades.append({"package": d["name"], "current": d["version"], "target": target,
                             "advisories": [v["id"] for v in vulns], "file": d["file"],
                             "severity": max((v["severity"] for v in vulns), key=lambda s: SEV_ORDER[s])})

    # Runtime end-of-life
    runtime = _python_runtime(root)
    if runtime and runtime in PYTHON_EOL and date.fromisoformat(PYTHON_EOL[runtime]) <= date.today():
        _add(findings, category="eol_runtime", rule="python-eol", severity="high", file="runtime",
             line=0, title=f"Python {runtime} is end-of-life (since {PYTHON_EOL[runtime]})",
             detail="No further security fixes are released for this runtime.", tool="fixdelivery-config",
             recommendation="Upgrade to Python 3.12 or newer.")

    if run_external_tools:
        _run_bandit(root, findings, tools_run, tools_unavailable)
        _run_pip_audit(root, findings, tools_run, tools_unavailable, upgrades)
        _run_semgrep(root, findings, tools_run, tools_unavailable)

    counts = {s: sum(1 for f in findings if f["severity"] == s) for s in SEV_ORDER}
    counts["total"] = len(findings)
    risk = next((s for s in ("critical", "high", "medium", "low") if counts.get(s)), "none")
    findings.sort(key=lambda f: -SEV_ORDER.get(f["severity"], 0))
    return {"findings": findings, "counts": counts, "risk_level": risk, "tools_run": tools_run,
            "tools_unavailable": tools_unavailable, "recommended_upgrades": upgrades,
            "dependencies": deps, "python_runtime": runtime}


def _bandit_cmd() -> list[str] | None:
    try:
        import bandit  # noqa: F401

        return [sys.executable, "-m", "bandit"]
    except ImportError:
        return ["bandit"] if shutil.which("bandit") else None


def _run_bandit(root, findings, tools_run, unavailable):
    cmd = _bandit_cmd()
    if not cmd:
        unavailable.append({"tool": "bandit", "reason": "not installed (pip install bandit)"})
        return
    try:
        r = subprocess.run(cmd + ["-r", str(root), "-f", "json", "-q", "-x", "tests,test,.venv,venv"],
                           capture_output=True, text=True, timeout=120)
        data = json.loads(r.stdout or "{}")
    except (subprocess.TimeoutExpired, json.JSONDecodeError, OSError) as e:
        unavailable.append({"tool": "bandit", "reason": f"failed to run: {e}"})
        return
    tools_run.append("bandit")
    seen = {(f["file"], f["line"]) for f in findings}
    for res in data.get("results", []):
        rel = res["filename"]
        try:
            rel = Path(res["filename"]).resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            pass
        if (rel, res["line_number"]) in seen:
            continue
        sev = res.get("issue_severity", "LOW").lower()
        _add(findings, category="dangerous_code", rule=res.get("test_id", ""), severity=sev if sev in SEV_ORDER else "low",
             file=rel, line=res["line_number"], title=res.get("issue_text", "")[:160],
             detail=(res.get("code") or "").strip()[:160], tool="bandit",
             recommendation=res.get("more_info", ""))


def _run_pip_audit(root, findings, tools_run, unavailable, upgrades):
    exe = shutil.which("pip-audit")
    if not exe or not (root / "requirements.txt").exists():
        unavailable.append({"tool": "pip-audit", "reason": "not installed (pip install pip-audit); offline advisory snapshot used"})
        return
    try:
        r = subprocess.run([exe, "-r", str(root / "requirements.txt"), "-f", "json", "--progress-spinner", "off",
                            "--no-deps", "--disable-pip"], capture_output=True, text=True, timeout=180)
        data = json.loads(r.stdout or "{}")
    except (subprocess.TimeoutExpired, json.JSONDecodeError, OSError) as e:
        unavailable.append({"tool": "pip-audit", "reason": f"failed (network required?): {e}"})
        return
    tools_run.append("pip-audit")
    known = {(f.get("package"), f.get("rule")) for f in findings}
    for dep in data.get("dependencies", []):
        for v in dep.get("vulns", []):
            if (dep["name"].lower(), v["id"]) in known:
                continue
            fixed = (v.get("fix_versions") or [""])[0]
            _add(findings, category="vulnerable_dependency", rule=v["id"], severity="high", file="requirements.txt",
                 line=0, title=f"{dep['name']} {dep.get('version')}: {v['id']}", detail=(v.get("description") or "")[:200],
                 tool="pip-audit", package=dep["name"].lower(), installed=dep.get("version"), fixed_in=fixed,
                 recommendation=f"Upgrade to {fixed}" if fixed else "No fixed version published yet.")


def _run_semgrep(root, findings, tools_run, unavailable):
    exe = shutil.which("semgrep")
    if not exe:
        unavailable.append({"tool": "semgrep", "reason": "not installed (pip install semgrep)"})
        return
    try:
        r = subprocess.run([exe, "scan", "--config", "p/python", "--json", "--quiet", "--metrics", "off", str(root)],
                           capture_output=True, text=True, timeout=300)
        data = json.loads(r.stdout or "{}")
    except (subprocess.TimeoutExpired, json.JSONDecodeError, OSError) as e:
        unavailable.append({"tool": "semgrep", "reason": f"failed: {e}"})
        return
    tools_run.append("semgrep")
    for res in data.get("results", []):
        sev = {"ERROR": "high", "WARNING": "medium"}.get(res.get("extra", {}).get("severity", ""), "low")
        try:
            rel = Path(res["path"]).resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            rel = res["path"]
        _add(findings, category="dangerous_code", rule=res.get("check_id", ""), severity=sev, file=rel,
             line=res.get("start", {}).get("line", 0), title=res.get("extra", {}).get("message", "")[:160],
             detail="", tool="semgrep", recommendation="")


def scan_patch(changes: list) -> list[dict]:
    """Scan only the lines added by a fix; returns security warnings for the approval page."""
    warnings = []
    for ch in changes:
        added = [l[1:] for l in ch.diff.splitlines() if l.startswith("+") and not l.startswith("+++")]
        for line in added:
            for rule, rx, sev in SECRET_RULES:
                if re.search(rx, line):
                    warnings.append({"file": ch.path, "severity": sev, "title": "Fix adds a credential-like value", "detail": line.strip()[:140]})
            for rule, rx, sev, title in DANGEROUS_RULES + [(r[0], r[1], r[2], r[3]) for r in CONFIG_RULES]:
                if re.search(rx, line):
                    warnings.append({"file": ch.path, "severity": sev, "title": f"Fix adds: {title}", "detail": line.strip()[:140]})
    return warnings
