"""Customer data retention: encryption at rest, deletion on request / by policy, and the signed certificate.

The forensic test uploads a "company" project, runs a real repair, deletes the data, then searches every file
under the storage folder and every row of the database for fragments of the company's code.
"""
import io
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from .conftest import register, wait_for_job

DEMO = Path(__file__).resolve().parent.parent / "demo_projects" / "shopkart"
# Strings that only exist inside the uploaded company code (plus a unique marker we add)
MARKER = "ACME_CONFIDENTIAL_7f3a9c"
CODE_FRAGMENTS = [MARKER, "total = base - discount_percent", "def get_order_history", "Assam Tea 500g"]


def company_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for f in DEMO.rglob("*"):
            if f.is_file() and "__pycache__" not in f.parts:
                data = f.read_bytes()
                if f.name == "config.py":
                    data += f"\nACME_NOTE = '{MARKER}'\n".encode()
                zf.writestr("acme-shop/" + f.relative_to(DEMO).as_posix(), data)
    return buf.getvalue()


def _fresh_user(client):
    from app.api import auth

    auth._attempts.clear()  # the registration rate limit is tested elsewhere; this suite needs extra accounts
    return register(client)


@pytest.fixture(scope="module")
def acme_user(client):
    return _fresh_user(client)


@pytest.fixture()
def company(client, acme_user, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "allow_local_sandbox_for_uploads", True)  # no Docker in the test sandbox
    h = acme_user
    p = client.post("/api/projects", headers=h, json={"name": "ACME Payments", "description": "",
                                                       "language": "python", "framework": "fastapi"}).json()
    r = client.post(f"/api/projects/{p['id']}/upload", headers=h,
                    files={"file": ("acme.zip", company_zip(), "application/zip")})
    assert r.status_code == 200, r.text
    return h, r.json()


def _storage() -> Path:
    from app.config import get_settings

    return Path(get_settings().storage_dir)


def _all_files_text(root: Path) -> list[tuple[Path, bytes]]:
    return [(f, f.read_bytes()) for f in root.rglob("*") if f.is_file()]


def _db_dump(project_id: int) -> str:
    """Every database row that belongs to one project (its issues, jobs and everything under its jobs)."""
    from sqlalchemy import inspect, text

    from app.database import engine

    out = []
    insp = inspect(engine)
    with engine.connect() as c:
        jobs = [r[0] for r in c.execute(text("SELECT id FROM repair_jobs WHERE project_id = :p"), {"p": project_id})]
        for t in insp.get_table_names():
            cols = {col["name"] for col in insp.get_columns(t)}
            if t == "projects":
                rows = c.execute(text('SELECT * FROM projects WHERE id = :p'), {"p": project_id})
            elif "project_id" in cols:
                rows = c.execute(text(f'SELECT * FROM "{t}" WHERE project_id = :p'), {"p": project_id})
            elif "job_id" in cols and jobs:
                rows = c.execute(text(f'SELECT * FROM "{t}" WHERE job_id IN ({",".join(":j%d" % i for i in range(len(jobs)))})'),
                                 {f"j{i}": j for i, j in enumerate(jobs)})
            elif t == "notifications" and jobs:
                rows = [r for j in jobs for r in c.execute(text("SELECT * FROM notifications WHERE link LIKE :l"), {"l": f"%{j}%"})]
            else:
                continue
            out.extend(" ".join(str(v) for v in row) for row in rows)
    return "\n".join(out)


def test_upload_is_encrypted_at_rest(client, company):
    h, p = company
    assert p["encrypted_at_rest"] is True
    pdir = _storage() / "projects" / str(p["id"])
    files = [f for f in pdir.rglob("*") if f.is_file()]
    assert [f.name for f in files] == ["source.enc"], files       # no plain files left after upload
    blob = files[0].read_bytes()
    for frag in CODE_FRAGMENTS:
        assert frag.encode() not in blob                            # the archive is ciphertext
    # the app can still read the code through the vault
    d = client.get(f"/api/projects/{p['id']}", headers=h).json()
    assert any(f["path"].endswith("pricing.py") for f in d["files"])
    f = client.get(f"/api/projects/{p['id']}/file", headers=h, params={"path": "app/config.py"})
    assert f.status_code == 200 and MARKER in f.json()["content"]
    # temporary decrypted copies are shredded after use
    assert not any((_storage() / "work").glob(f"p{p['id']}-*"))


def test_repair_then_delete_leaves_no_trace(client, company):
    h, p = company
    pid = p["id"]
    sc = {s["key"]: s for s in client.get("/api/demo/scenarios").json()}["wrong-response"]
    r = client.post("/api/issues", headers=h, data={
        "project_id": pid, "title": sc["title"], "description": sc["description"] + " " + MARKER,
        "error_log": sc["error_log"], "severity": sc["severity"], "category": sc["category"], "tier": sc["tier"]},
        files={"attachments": ("trace.log", f"stack trace with {MARKER}".encode(), "text/plain")})
    assert r.status_code == 201, r.text
    job = wait_for_job(client, h, r.json()["job"]["id"])
    assert job["status"] == "WAITING_FOR_APPROVAL", job.get("error_message")
    assert not any((_storage() / "work").glob(f"p{pid}-*"))         # working copy shredded after the job

    # before deletion the company data is present (sanity check that the search below can find it)
    before = _db_dump(pid)
    assert MARKER in before and CODE_FRAGMENTS[1] in before

    r = client.post(f"/api/projects/{pid}/delete-data", headers=h)
    assert r.status_code == 200, r.text
    cert = r.json()["certificate"]
    assert cert["key_destroyed"] is True and cert["number"].startswith("FDD-")
    assert cert["items"]["attachments"] == 1 and cert["items"]["jobs"] == 1

    # ---- forensic check: nothing of the company's code survives on disk or in the database
    for f, data in _all_files_text(_storage()):
        if f"projects/{pid}/" in f.as_posix() or f"p{pid}-" in f.as_posix():
            pytest.fail(f"leftover project file {f}")
    leftovers = [str(f) for f, data in _all_files_text(_storage()) if MARKER.encode() in data]
    assert leftovers == [], leftovers
    dump = _db_dump(pid)
    for frag in CODE_FRAGMENTS[:2]:
        assert frag not in dump, f"{frag!r} still in the database"

    # what stays: the job, its signed verdict, no code
    j = client.get(f"/api/jobs/{job['id']}", headers=h).json()
    assert j["report"]["status"] == "VERIFIED" and j["code_changes"][0]["diff"] == ""
    assert any(e["stage"] == "DATA_DELETED" for e in j["events"])

    # certificate is signed, verifiable and downloadable as a PDF
    c = client.get(f"/api/projects/{pid}/deletion-certificate", headers=h).json()
    assert c["signature_valid"] is True
    pdf = client.get(f"/api/projects/{pid}/deletion-certificate.pdf", headers=h)
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"

    # the project cannot be used for new repairs and cannot be deleted twice
    d = client.get(f"/api/projects/{pid}", headers=h).json()
    assert d["data_deleted_at"] and d["has_source"] is False and d["encrypted_at_rest"] is False
    assert client.post(f"/api/projects/{pid}/delete-data", headers=h).status_code == 409
    assert client.post(f"/api/jobs/{job['id']}/approve", headers=h, json={"feedback": ""}).status_code == 409
    r = client.post("/api/issues", headers=h, data={"project_id": pid, "title": "new bug", "description": "x"})
    assert r.status_code == 400


def test_certificate_tampering_is_detected(client, company):
    from app.database import SessionLocal
    from app.models import DeletionCertificate
    from app.security import verify_record
    from app.services.retention import certificate_record

    h, p = company
    client.post(f"/api/projects/{p['id']}/delete-data", headers=h)
    db = SessionLocal()
    try:
        cert = db.query(DeletionCertificate).filter(DeletionCertificate.project_id == p["id"]).one()
        assert verify_record(certificate_record(cert), cert.signature)
        forged = certificate_record(cert)
        forged["items"]["encryption_key_destroyed"] = False
        assert not verify_record(forged, cert.signature)
    finally:
        db.close()


def test_other_users_cannot_delete_or_read_certificate(client, company):
    h, p = company
    other = _fresh_user(client)
    assert client.post(f"/api/projects/{p['id']}/delete-data", headers=other).status_code == 404
    client.post(f"/api/projects/{p['id']}/delete-data", headers=h)
    assert client.get(f"/api/projects/{p['id']}/deletion-certificate", headers=other).status_code == 404


def test_policy_after_delivery_deletes_automatically(client, company):
    from app.database import SessionLocal
    from app.models import Project
    from app.services.retention import deletion_due_at, sweep_retention

    h, p = company
    pid = p["id"]
    assert client.patch(f"/api/projects/{pid}/retention", headers=h, json={"policy": "bogus"}).status_code == 400
    r = client.patch(f"/api/projects/{pid}/retention", headers=h, json={"policy": "after_delivery"})
    assert r.status_code == 200 and r.json()["due_at"] is None       # nothing delivered yet

    sc = {s["key"]: s for s in client.get("/api/demo/scenarios").json()}["database-error"]
    jid = client.post("/api/issues", headers=h, data={
        "project_id": pid, "title": sc["title"], "description": sc["description"], "error_log": sc["error_log"],
        "severity": sc["severity"], "category": sc["category"], "tier": "planned"}).json()["job"]["id"]
    job = wait_for_job(client, h, jid)
    assert job["status"] == "WAITING_FOR_APPROVAL"
    assert client.post(f"/api/jobs/{jid}/approve", headers=h, json={"feedback": "ok"}).status_code == 200

    db = SessionLocal()
    try:
        proj = db.get(Project, pid)
        assert deletion_due_at(db, proj) is None                     # approved but not paid: not delivered
        from app.models import Invoice
        inv = db.query(Invoice).filter(Invoice.job_id == jid).one()
        inv.status, inv.paid_at = "paid", datetime.now(timezone.utc)
        db.commit()
        due = deletion_due_at(db, proj)
        assert due is not None
        assert sweep_retention(db, now=due - timedelta(minutes=1)) == []    # still inside the grace period
        done = sweep_retention(db, now=due + timedelta(seconds=1))
        assert len(done) == 1
        db.refresh(proj)
        assert proj.data_deleted_at is not None and proj.data_key_wrapped is None
    finally:
        db.close()
    assert not (_storage() / "projects" / str(pid)).exists()
    c = client.get(f"/api/projects/{pid}/deletion-certificate", headers=h).json()
    assert c["reason"] == "after_delivery" and c["requested_by"] == "automatic retention policy"


def test_policy_24h_deletes_after_period(client, company):
    from app.database import SessionLocal
    from app.models import Project
    from app.services.retention import sweep_retention

    h, p = company
    client.patch(f"/api/projects/{p['id']}/retention", headers=h, json={"policy": "24h"})
    db = SessionLocal()
    try:
        assert sweep_retention(db, now=datetime.now(timezone.utc) + timedelta(hours=23)) == []
        assert len(sweep_retention(db, now=datetime.now(timezone.utc) + timedelta(hours=25))) >= 1
        assert db.get(Project, p["id"]).data_deleted_at is not None
    finally:
        db.close()


def test_deleting_project_issues_certificate(client, company):
    h, p = company
    r = client.delete(f"/api/projects/{p['id']}", headers=h)
    assert r.status_code == 200 and r.json()["certificate"]["key_destroyed"] is True
    assert not (_storage() / "projects" / str(p["id"])).exists()


def test_outbox_has_no_customer_code(client, company):
    """Emails saved locally (when SMTP is not configured) must not carry the customer's code or logs."""
    from app.config import get_settings

    h, p = company
    sc = {s["key"]: s for s in client.get("/api/demo/scenarios").json()}["invalid-input"]
    jid = client.post("/api/issues", headers=h, data={
        "project_id": p["id"], "title": sc["title"], "description": sc["description"] + " " + MARKER,
        "error_log": sc["error_log"] + "\n" + MARKER, "severity": sc["severity"], "category": sc["category"],
        "tier": sc["tier"]}).json()["job"]["id"]
    wait_for_job(client, h, jid)
    outbox = Path(get_settings().storage_dir).parent / "outbox"
    hits = [f.name for f in outbox.rglob("*") if f.is_file() and MARKER.encode() in f.read_bytes()]
    assert hits == [], hits


def test_startup_seals_legacy_plain_sources(tmp_path):
    """Code stored before the vault existed is encrypted at start-up and the plain copy removed."""
    from app.database import SessionLocal
    from app.models import Project, User
    from app.services.storage import project_dir
    from app.services.vault import is_sealed, seal_legacy_sources, source_workspace

    db = SessionLocal()
    try:
        owner = db.query(User).first()
        p = Project(owner_id=owner.id, name="legacy-plain", framework="python")
        db.add(p)
        db.commit()
        root = project_dir(p.id)
        root.mkdir(parents=True, exist_ok=True)
        (root / "secret.py").write_text("TOKEN = 'LEGACY-MARKER-123'\n")
        r = seal_legacy_sources(db, shred_work=False)
        db.refresh(p)
        assert r["sealed"] >= 1
        assert is_sealed(p)
        assert not root.exists()
        with source_workspace(p) as w:
            assert "LEGACY-MARKER-123" in (w / "secret.py").read_text()
    finally:
        db.close()
