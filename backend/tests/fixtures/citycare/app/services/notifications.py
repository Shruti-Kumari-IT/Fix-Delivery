"""Builds the SMS that goes to a patient. Sending is done by the SMS gateway (not included)."""
from ..core import store


def sms_for_patient(patient_id: int) -> dict:
    p = store.get("patient", patient_id)
    urgent = [a for a in p["alerts"] if a.startswith("CRITICAL")]
    text = f"Dear {p['name']}, your report is ready."
    if urgent:
        text += " Please call the hospital today regarding: " + "; ".join(urgent)
    return {"to": p["phone"], "text": text}


def link_lab_alerts(order: dict) -> None:
    """Copy critical lab alerts onto the patient record so the SMS mentions them."""
    p = store.get("patient", order["patient_id"])
    for a in order["alerts"]:
        if a.startswith("CRITICAL") and a not in p["alerts"]:
            p["alerts"].append(a)
