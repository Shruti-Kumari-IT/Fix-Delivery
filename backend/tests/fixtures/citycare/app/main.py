"""CityCare Hospital Management API."""
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from .services import appointments, billing, lab, notifications, patients

app = FastAPI(title="CityCare HMS")


class PatientIn(BaseModel):
    name: str
    phone: str
    allergies: list[str] = []


class InvoiceIn(BaseModel):
    patient_id: int
    items: list[str]


class BookIn(BaseModel):
    patient_id: int
    doctor: str
    slot: str
    urgent: bool = False


class ResultIn(BaseModel):
    value: float


@app.post("/patients")
def register(body: PatientIn):
    return patients.register(body.name, body.phone, body.allergies)


@app.get("/patients/{pid}")
def get_patient(pid: int):
    p = patients.get(pid)
    if not p:
        raise HTTPException(404, "Patient not found")
    return p


@app.post("/appointments")
def book(body: BookIn):
    return appointments.book(body.patient_id, body.doctor, body.slot, body.urgent)


@app.post("/invoices")
def invoice(body: InvoiceIn):
    return billing.create_invoice(body.patient_id, body.items)


@app.post("/lab/orders/{pid}/{test}")
def order(pid: int, test: str):
    return lab.order_test(pid, test)


@app.post("/lab/orders/{oid}/result")
def result(oid: int, body: ResultIn):
    o = lab.record_result(oid, body.value)
    notifications.link_lab_alerts(o)
    return o


@app.get("/patients/{pid}/sms")
def sms(pid: int):
    return notifications.sms_for_patient(pid)
