"""Doctor appointments."""
from ..core import store
from ..core.records import add_audit, new_record


def book(patient_id: int, doctor: str, slot: str, urgent: bool = False, actor: str = "reception") -> dict:
    appt = new_record("appointment", patient_id=patient_id, doctor=doctor, slot=slot)
    if urgent:
        appt["tags"].append("urgent")
    patient = store.get("patient", patient_id)
    if patient:
        # show the patient's clinical alerts to the doctor on the appointment card
        appt["patient_alerts"] = [a for a in patient["alerts"] if a.startswith("ALLERGY")]
    add_audit(appt, actor, "booked")
    return store.save(appt)
