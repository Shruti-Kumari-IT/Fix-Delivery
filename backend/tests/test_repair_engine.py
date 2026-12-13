"""Built-in repair engine (no AI service, no cost): real hidden bugs fixed and verified end to end.

Each fixture project has a bug that its own test suite does not catch. The customer supplies one failing
test; the engine localizes the bug, searches fix patterns in the Error Twin and must deliver exactly the
expected fix, with a quality report.
"""
import io
import zipfile
from pathlib import Path

import pytest

from .conftest import register, wait_for_job

FIXTURES = Path(__file__).parent / "fixtures"

MEDI_TEST = '''
from datetime import datetime


def _patient_with_two_reports(conn):
    from app import db
    pid = db.add_patient(conn, "Asha Verma", "9000000001")
    when = datetime(2026, 12, 1, 9, 0)
    r1 = db.add_report(conn, pid, "Blood Sugar", "96 mg/dL", when)
    r2 = db.add_report(conn, pid, "Blood Sugar", "96 mg/dL", when)  # repeat test the same morning
    return pid, r1, r2


def test_each_report_downloads_its_own_document(client, conn):
    pid, r1, r2 = _patient_with_two_reports(conn)
    h = {"x-patient-id": str(pid)}
    assert f"#{r1}" in client.get(f"/reports/{r1}/download", headers=h).text
    assert f"#{r2}" in client.get(f"/reports/{r2}/download", headers=h).text


def test_repeat_download_is_served_from_cache(client, conn, monkeypatch):
    from app import cache
    pid, r1, _ = _patient_with_two_reports(conn)
    h = {"x-patient-id": str(pid)}
    first = client.get(f"/reports/{r1}/download", headers=h).text
    rebuilt = []
    monkeypatch.setattr(cache, "put", lambda key, value: rebuilt.append(key))
    assert client.get(f"/reports/{r1}/download", headers=h).text == first
    assert rebuilt == []  # the second download did not rebuild the document
'''

CITY_TEST = '''
from app.services import billing, patients


def test_new_patient_does_not_inherit_other_patients_alerts():
    patients.register("A", "1", ["penicillin"])
    b = patients.register("B", "2")
    assert b["alerts"] == []
    assert len(billing.create_invoice(b["id"], ["consultation"])["audit"]) == 1
'''


def _zip(folder: Path) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for f in sorted(folder.rglob("*")):
            if f.is_file() and "__pycache__" not in f.parts:
                z.write(f, f.relative_to(folder).as_posix())
    return buf.getvalue()


@pytest.fixture()
def user(client, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "allow_local_sandbox_for_uploads", True)  # no Docker in the test sandbox
    from app.api import auth

    auth._attempts.clear()
    return register(client)


def _repair(client, h, name, folder, title, test, category="runtime"):
    p = client.post("/api/projects", headers=h, json={"name": name, "description": "", "language": "python",
                                                     "framework": "fastapi"}).json()
    r = client.post(f"/api/projects/{p['id']}/upload", headers=h,
                    files={"file": (f"{folder}.zip", _zip(FIXTURES / folder), "application/zip")})
    assert r.status_code == 200, r.text
    r = client.post("/api/issues", headers=h, data={"project_id": p["id"], "title": title, "description": "",
                                                   "category": category, "repro_test": test})
    assert r.status_code in (200, 201), r.text
    return wait_for_job(client, h, r.json()["job"]["id"], timeout=600)


def test_engine_fixes_cache_key_bug(client, user):
    job = _repair(client, user, "MediReport", "medireport", "Patients download the wrong report", MEDI_TEST)
    assert job["status"] == "WAITING_FOR_APPROVAL", job.get("investigation_notes") or job.get("error_message")
    patch = "".join(c["diff"] for c in job["code_changes"])
    assert "-    return f\"report:{report['patient_id']}:{day}\"" in patch
    assert "+    return f\"report:{report['id']}:{day}\"" in patch
    s = job["repair_search"]
    assert s["fix"]["pattern"] == "wrong_key" and s["fix"]["file"] == "app/reports.py"
    q = job["quality"]
    assert q["cost_inr"] == 0 and q["verification"]["newly_broken"] == []
    assert q["verification"]["regression_passed"] == q["verification"]["regression_total"] == 5
    assert q["commit_message"].startswith("fix(app/reports): ")
    assert all(s["met"] for s in q["standards"]), [s for s in q["standards"] if not s["met"]]


def test_engine_fixes_shallow_copy_bug(client, user):
    job = _repair(client, user, "CityCare HMS", "citycare", "Patients see other patients' allergy alerts", CITY_TEST)
    assert job["status"] == "WAITING_FOR_APPROVAL", job.get("investigation_notes") or job.get("error_message")
    patch = "".join(c["diff"] for c in job["code_changes"])
    assert "+import copy" in patch and "+    record = copy.deepcopy(BASE_RECORD)" in patch
    assert job["code_changes"][0]["file_path"] == "app/core/records.py"
    assert job["quality"]["defect"]["pattern"] == "Shared nested data after a shallow copy"
    assert "Refs: " in job["quality"]["commit_message"]


def test_engine_asks_for_a_failing_test_instead_of_guessing(client, user):
    p = client.post("/api/projects", headers=user, json={"name": "NoTest", "description": "", "language": "python",
                                                        "framework": "fastapi"}).json()
    client.post(f"/api/projects/{p['id']}/upload", headers=user,
                files={"file": ("m.zip", _zip(FIXTURES / "medireport"), "application/zip")})
    r = client.post("/api/issues", headers=user, data={"project_id": p["id"], "title": "Wrong report sometimes"})
    job = wait_for_job(client, user, r.json()["job"]["id"], timeout=300)
    assert job["status"] == "NEEDS_INVESTIGATION"
    assert "failing test" in job["investigation_notes"]
    assert not job["code_changes"]


def test_bad_reproduction_test_is_rejected_at_submission(client, user):
    r = client.post("/api/projects", headers=user, json={"name": "Bad test", "description": "", "language": "python",
                                                        "framework": "fastapi"})
    assert r.status_code in (200, 201), r.text
    p = r.json()
    client.post(f"/api/projects/{p['id']}/upload", headers=user,
                files={"file": ("m.zip", _zip(FIXTURES / "medireport"), "application/zip")})
    r = client.post("/api/issues", headers=user, data={"project_id": p["id"], "title": "Bug here",
                                                      "repro_test": "import os\nos.system('rm -rf /')\n"})
    assert r.status_code == 400 and "Reproduction test" in r.json()["detail"]


# ------------------------------------------------------------------------------------------- unit tests
def test_operators_produce_expected_fix_patterns():
    from app.services.repair.operators import candidates_for_file

    src = ('def add_item(item, basket=[]):\n    basket.append(item)\n    return basket\n\n\n'
           'def last_index(xs):\n    for i in range(len(xs)):\n        if i < len(xs) - 1:\n            pass\n    return i\n')
    cands = candidates_for_file("m.py", src, {2: 1.0, 3: 1.0, 7: 0.5, 8: 0.5})
    by = {c.pattern: c for c in cands}
    md = by["mutable_default"].new_source
    assert "def add_item(item, basket=None):\n    if basket is None:\n        basket = []\n    basket.append(item)" in md
    assert any(c.pattern == "off_by_one" and "i <= len(xs) - 1" in c.new_source for c in cands)
    inv = [c for c in cands if "i > len(xs)" in c.new_source]
    assert inv and inv[0].tier == 2          # inverting a comparison is tried only after precise patterns


def test_edits_round_trip_and_are_unique():
    from app.services.ai.base import Edit  # noqa: F401
    from app.services.repair.search import edits_from_texts

    before = "import os\n\nx = 1\ny = 1\nx = 1\n"
    after = "import copy\nimport os\n\nx = 1\ny = 2\nx = 1\n"
    edits = edits_from_texts("f.py", before, after)
    text = before
    for e in edits:
        assert text.count(e.search) == 1
        text = text.replace(e.search, e.replace, 1)
    assert text == after


def test_behaviour_change_metric():
    from app.services.repair.search import behaviour_change

    base = {"t1": {("a.py", 1), ("a.py", 2)}, "t2": {("a.py", 5)}}
    assert behaviour_change(base, base) == 0.0
    assert behaviour_change(base, {"t1": {("a.py", 1)}, "t2": {("a.py", 5)}}) == 0.25


# ------------------------------------------------------------------------------------------- bug scan
def _scan(client, h, folder, name):
    p = client.post("/api/projects", headers=h, json={"name": name, "description": "", "language": "python",
                                                     "framework": "fastapi"}).json()
    client.post(f"/api/projects/{p['id']}/upload", headers=h,
                files={"file": (f"{folder}.zip", _zip(FIXTURES / folder), "application/zip")})
    r = client.post(f"/api/security/projects/{p['id']}/bugscan", headers=h)
    assert r.status_code == 202, r.text
    import time as _t
    for _ in range(300):
        s = client.get(f"/api/security/projects/{p['id']}/bugscan/latest", headers=h).json()
        if s["status"] != "running":
            return p, s
        _t.sleep(1)
    raise AssertionError("bug scan did not finish")


def test_bug_scan_finds_hidden_bugs_without_a_bug_report(client, user):
    _, s = _scan(client, user, "citycare", "CityCare scan")
    assert s["status"] == "done", s["error"]
    rules = {(f["rule"], f["file"]) for f in s["findings"]}
    assert ("FD-SHALLOW-COPY", "app/core/records.py") in rules
    _, s = _scan(client, user, "medireport", "MediReport scan")
    assert ("FD-CACHE-KEY", "app/reports.py") in {(f["rule"], f["file"]) for f in s["findings"]}
    assert s["summary"]["runtime"]["tests"]["passed"] == 5


def test_bug_scan_finds_api_crash_and_engine_fixes_it(client, user):
    p, s = _scan(client, user, "inventory", "Inventory scan")
    crashes = [f for f in s["findings"] if f["rule"] == "API-CRASH"]
    assert crashes and crashes[0]["fixable"], s["findings"]
    f = crashes[0]
    assert "ZeroDivisionError" in f["message"] and f["file"] == "app/main.py"
    r = client.post("/api/issues", headers=user, data={"project_id": p["id"], "title": f["issue"]["title"],
                                                      "category": "api", "repro_test": f["issue"]["repro_test"],
                                                      "error_log": f["issue"]["error_log"]})
    job = wait_for_job(client, user, r.json()["job"]["id"], timeout=600)
    assert job["status"] == "WAITING_FOR_APPROVAL", job.get("investigation_notes")
    patch = "".join(c["diff"] for c in job["code_changes"])
    assert "if item[\"qty\"] else 0" in patch


def test_support_chat_answers_instantly(client, user):
    r = client.post("/api/support/messages", headers=user, json={"body": "Can you find bug in my project"})
    assert r.status_code == 201
    msgs = client.get("/api/support/messages", headers=user).json()["messages"]
    assert msgs[-1]["sender"] == "bot" and "Find bugs" in msgs[-1]["body"]
    client.post("/api/support/messages", headers=user, json={"body": "what is the status of my repair"})
    assert "latest activity" in client.get("/api/support/messages", headers=user).json()["messages"][-1]["body"].lower() \
        or "no repair jobs" in client.get("/api/support/messages", headers=user).json()["messages"][-1]["body"].lower()


def test_free_whatsapp_alert_uses_callmebot(client, user, monkeypatch):
    import httpx

    from app.services import messaging

    calls = []

    class R:
        status_code, text = 200, "Message queued. You will receive it in a few seconds."

    monkeypatch.setattr(httpx, "get", lambda url, params=None, timeout=None: calls.append((url, params)) or R())
    r = client.patch("/api/auth/me", headers=user, json={"phone": "9876543210", "notify_whatsapp": True,
                                                         "callmebot_apikey": "1234567"})
    assert r.status_code == 200 and r.json()["whatsapp_free_ready"] is True
    out = client.post("/api/auth/test-message", headers=user).json()
    assert out["whatsapp"] == "sent"
    assert calls[0][1]["phone"] == "+919876543210" and calls[0][1]["apikey"] == "1234567"
    assert messaging.configured()["whatsapp_free"]


def test_bug_scan_cache_key_finding_is_fixed_automatically(client, user):
    p, s = _scan(client, user, "medireport", "MediReport autofix")
    f = next(f for f in s["findings"] if f["rule"] == "FD-CACHE-KEY")
    assert f["fixable"] and "def test_" in f["issue"]["repro_test"]
    r = client.post("/api/issues", headers=user, data={"project_id": p["id"], "title": f["issue"]["title"],
                                                      "category": f["issue"]["category"], "repro_test": f["issue"]["repro_test"],
                                                      "description": f["issue"]["description"]})
    assert r.status_code in (200, 201), r.text
    job = wait_for_job(client, user, r.json()["job"]["id"], timeout=600)
    assert job["status"] == "WAITING_FOR_APPROVAL", job.get("investigation_notes")
    assert "+    return f\"report:{report['id']}:{day}\"" in "".join(c["diff"] for c in job["code_changes"])


def test_bug_scan_then_fix_everything_librarydesk(client, user):
    p, s = _scan(client, user, "librarydesk", "LibraryDesk")
    fixable = [f for f in s["findings"] if f["fixable"]]
    assert {f["rule"] for f in fixable} == {"TEST-FAIL", "API-CRASH"}
    for f in fixable:
        r = client.post("/api/issues", headers=user, data={"project_id": p["id"], "title": f["issue"]["title"][:200],
                                                          "category": f["issue"]["category"],
                                                          "repro_test": f["issue"]["repro_test"]})
        job = wait_for_job(client, user, r.json()["job"]["id"], timeout=600)
        assert job["status"] == "WAITING_FOR_APPROVAL", job.get("investigation_notes")


def test_no_shared_demo_login_and_demo_mail_not_sent(client):
    from app.config import get_settings
    from app.services.email import deliverable

    r = client.post("/api/auth/login", json={"email": get_settings().demo_user_email, "password": "DemoPass123!"})
    assert r.status_code in (401, 403)
    assert not deliverable("demo@fixdelivery.dev") and not deliverable("x@shop.test") and deliverable("me@gmail.com")


def test_invoice_numbers_stay_unique_after_deletions():
    from app.database import SessionLocal
    from app.models import Invoice
    from app.services.billing import _next_number

    db = SessionLocal()
    try:
        nums = {n for (n,) in db.query(Invoice.number).all()}
        assert _next_number(db) not in nums
    finally:
        db.close()
