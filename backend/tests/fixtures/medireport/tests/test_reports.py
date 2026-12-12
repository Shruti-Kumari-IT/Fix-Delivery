from datetime import datetime


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_patient_downloads_own_report(client, conn):
    from app import db
    pid = db.add_patient(conn, "Asha Verma", "9000000001")
    rid = db.add_report(conn, pid, "Blood Sugar (Fasting)", "96 mg/dL - normal", datetime(2026, 12, 1, 9, 0))
    r = client.get(f"/reports/{rid}/download", headers={"x-patient-id": str(pid)})
    assert r.status_code == 200
    assert "Asha Verma" in r.text and "96 mg/dL" in r.text


def test_cannot_download_other_patients_report(client, conn):
    from app import db
    a = db.add_patient(conn, "Asha Verma", "9000000001")
    b = db.add_patient(conn, "Rohan Das", "9000000002")
    rid = db.add_report(conn, b, "Lipid Profile", "LDL 160 mg/dL - high", datetime(2026, 12, 1, 9, 0))
    r = client.get(f"/reports/{rid}/download", headers={"x-patient-id": str(a)})
    assert r.status_code == 403


def test_list_reports(client, conn):
    from app import db
    pid = db.add_patient(conn, "Asha Verma", "9000000001")
    db.add_report(conn, pid, "Blood Sugar (Fasting)", "96 mg/dL", datetime(2026, 11, 2, 9, 0))
    db.add_report(conn, pid, "Thyroid (TSH)", "2.1 mIU/L", datetime(2026, 12, 1, 9, 0))
    r = client.get(f"/patients/{pid}/reports", headers={"x-patient-id": str(pid)})
    assert [x["test_name"] for x in r.json()] == ["Thyroid (TSH)", "Blood Sugar (Fasting)"]


def test_unknown_report(client):
    assert client.get("/reports/999/download", headers={"x-patient-id": "1"}).status_code == 404
