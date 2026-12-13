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
