"""End-to-end check of the free built-in repair engine against the running website (real Docker twins).

Creates (once) a verified QA account directly in the database, signs in, uploads the two bundled sample projects with hidden bugs
(backend/tests/fixtures), reports each bug with one failing test, waits for the repair and prints the result.
Usage (server running):  .venv\\Scripts\\python.exe scripts\\e2e_engine.py
"""
import io
import sys
import time
import zipfile
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent


def _base() -> str:
    if len(sys.argv) > 1:
        return sys.argv[1]
    import re
    try:
        m = re.search(r"Uvicorn running on (http://[\d.]+:\d+)", (ROOT / "server-log.txt").read_text(errors="replace"))
        if m:
            return m.group(1)
    except OSError:
        pass
    return "http://127.0.0.1:8000"


BASE = _base()
FIX = ROOT / "backend" / "tests" / "fixtures"
sys.path.insert(0, str(ROOT / "backend"))
import os  # noqa: E402

os.chdir(ROOT / "backend")
# the app's real settings (.env, real database) must load BEFORE the test module, whose conftest points to a temp DB
from app.database import SessionLocal  # noqa: E402
from app.models import User  # noqa: E402
from app.security import hash_password  # noqa: E402
from tests.test_repair_engine import CITY_TEST, MEDI_TEST  # noqa: E402

CASES = [("MediReport (engine check)", "medireport", "Patients download the wrong lab report", MEDI_TEST),
         ("CityCare HMS (engine check)", "citycare", "New patients show other patients' allergy alerts", CITY_TEST)]


def zip_folder(folder: Path) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for f in sorted(folder.rglob("*")):
            if f.is_file() and "__pycache__" not in f.parts:
                z.write(f, f.relative_to(folder).as_posix())
    return buf.getvalue()


def main() -> int:
    sys.stdout.reconfigure(line_buffering=True)
    print("Server:", BASE)
    c = httpx.Client(base_url=BASE, timeout=120)
    import secrets
    pw_file = ROOT / ".qa-account"
    if pw_file.exists():
        email, pw = pw_file.read_text().split()
    else:
        email, pw = "qa-engine@example.com", "Qa-" + secrets.token_urlsafe(12) + "9"
        pw_file.write_text(f"{email} {pw}")
    db = SessionLocal()
    u = db.query(User).filter(User.email == email).first()
    if not u:
        db.add(User(email=email, hashed_password=hash_password(pw), role="customer", full_name="QA engine check",
                    company="Fix Delivery QA", email_verified=True))
        db.commit()
    db.close()
    r = c.post("/api/auth/login", json={"email": email, "password": pw})
    r.raise_for_status()
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    info = c.get("/api/system/info", headers=h).json()
    print("AI engine:", info.get("ai_provider"), "| twin runner:", info.get("twin_runner"))
    ok = True
    for name, folder, title, test in CASES:
        print(f"\n===== {name}")
        p = c.post("/api/projects", headers=h, json={"name": name, "description": "", "language": "python",
                                                     "framework": "fastapi"})
        if p.status_code >= 400:
            print("create project failed:", p.text); ok = False; continue
        pid = p.json()["id"]
        u = c.post(f"/api/projects/{pid}/upload", headers=h, files={"file": (f"{folder}.zip", zip_folder(FIX / folder), "application/zip")})
        if u.status_code >= 400:
            print("upload failed:", u.text); ok = False; continue
        i = c.post("/api/issues", headers=h, data={"project_id": pid, "title": title, "category": "runtime",
                                                    "severity": "high", "repro_test": test})
        if i.status_code >= 400:
            print("issue failed:", i.text); ok = False; continue
        jid = i.json()["job"]["id"]
        t0 = time.time()
        while True:
            j = c.get(f"/api/jobs/{jid}", headers=h).json()
            if j["status"] in ("WAITING_FOR_APPROVAL", "FAILED", "NEEDS_INVESTIGATION", "COMPLETED"):
                break
            if time.time() - t0 > 1200:
                print("timed out in status", j["status"]); break
            time.sleep(5)
        print("job", jid, "->", j["status"], f"in {time.time() - t0:.0f}s", "| runner:", j.get("runner"))
        s = j.get("repair_search") or {}
        if s.get("fix"):
            f = s["fix"]
            print(f"fix: {f['file']}:{f['line']} {f['before']}  ->  {f['after']}  ({f['pattern_title']}); "
                  f"{s['tried']} of {s['generated']} candidates tested in {s['seconds']}s")
        for ch in j.get("code_changes", []):
            print(ch["diff"])
        q = j.get("quality")
        if q:
            met = sum(1 for x in q["standards"] if x["met"])
            print(f"quality: {met}/{len(q['standards'])} standard checks met; verdict: {q['verdict']}; "
                  f"static analysis: {', '.join(q['static_analysis']['tools'])}")
            for x in q["standards"]:
                if not x["met"]:
                    print("  NOT MET:", x["standard"], x["characteristic"], "-", x["evidence"])
            print(q["commit_message"].splitlines()[0])
        else:
            print("notes:", j.get("investigation_notes") or j.get("error_message"))
        if j["status"] == "WAITING_FOR_APPROVAL":
            a = c.post(f"/api/jobs/{jid}/approve", headers=h, json={"note": "e2e check"})
            print("approve:", a.status_code, a.json().get("status") if a.status_code < 400 else a.text[:200])
            ok = ok and a.status_code < 400
        ok = ok and j["status"] == "WAITING_FOR_APPROVAL"
    # ---------------------------------------------------------------- bug scan (no bug report)
    for name, folder in (("Inventory (bug scan check)", "inventory"), ("CityCare (bug scan check)", "citycare")):
        print(f"\n===== Bug scan: {name}")
        p = c.post("/api/projects", headers=h, json={"name": name, "description": "", "language": "python",
                                                     "framework": "fastapi"})
        if p.status_code >= 400:
            print("create project failed:", p.text); ok = False; continue
        pid = p.json()["id"]
        c.post(f"/api/projects/{pid}/upload", headers=h, files={"file": (f"{folder}.zip", zip_folder(FIX / folder), "application/zip")})
        c.post(f"/api/security/projects/{pid}/bugscan", headers=h)
        t0 = time.time()
        while True:
            s = c.get(f"/api/security/projects/{pid}/bugscan/latest", headers=h).json()
            if s["status"] != "running" or time.time() - t0 > 900:
                break
            time.sleep(5)
        print("status", s["status"], f"in {time.time() - t0:.0f}s;", s["summary"].get("total"), "findings;",
              s["summary"].get("fixable"), "auto-fixable; checks:", ", ".join(s["summary"].get("tools", [])))
        for f in s["findings"][:8]:
            print(f"  [{f['severity']}] {f['title']} ({f['file']}:{f['line']})" + ("  <- auto-fixable" if f["fixable"] else ""))
        ok = ok and s["status"] == "done" and s["summary"].get("total", 0) > 0
    print("\nRESULT:", "ALL FIXED AND VERIFIED" if ok else "SEE ABOVE")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
