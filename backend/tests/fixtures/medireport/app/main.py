"""MediReport: patients download their lab reports."""
from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import PlainTextResponse

from . import db
from .reports import render_report

app = FastAPI(title="MediReport")


def _conn():
    return db.connect()


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/patients/{patient_id}/reports")
def list_patient_reports(patient_id: int, x_patient_id: int = Header(...)):
    if x_patient_id != patient_id:
        raise HTTPException(403, "You can only see your own reports")
    conn = _conn()
    return [dict(r) for r in db.list_reports(conn, patient_id)]


@app.get("/reports/{report_id}/download", response_class=PlainTextResponse)
def download_report(report_id: int, x_patient_id: int = Header(...)):
    conn = _conn()
    report = db.get_report(conn, report_id)
    if report is None:
        raise HTTPException(404, "Report not found")
    if report["patient_id"] != x_patient_id:
        raise HTTPException(403, "This report belongs to another patient")
    patient = db.get_patient(conn, x_patient_id)
    return render_report(report, patient)
