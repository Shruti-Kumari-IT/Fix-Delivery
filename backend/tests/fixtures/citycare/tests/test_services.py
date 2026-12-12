"""Each service is tested on its own, the way the teams own them."""
from app.services import appointments, billing, lab, notifications, patients


def test_register_patient_with_allergy():
    p = patients.register("Asha Verma", "9000000001", ["penicillin"])
    assert "ALLERGY: penicillin" in p["alerts"]
    assert p["audit"][-1]["action"] == "registered"


def test_invoice_total():
    inv = billing.create_invoice(1, ["consultation", "blood_test"])
    assert inv["total"] == 850


def test_high_value_invoice_is_tagged():
    inv = billing.create_invoice(1, ["mri"])
    assert "high-value" in inv["tags"]


def test_urgent_appointment():
    p = patients.register("Rohan Das", "9000000002")
    appt = appointments.book(p["id"], "Dr Mehta", "2026-12-14 10:00", urgent=True)
    assert "urgent" in appt["tags"]


def test_critical_lab_result_reaches_sms():
    p = patients.register("Meera Iyer", "9000000003")
    o = lab.order_test(p["id"], "potassium")
    o = lab.record_result(o["id"], 6.8)
    notifications.link_lab_alerts(o)
    sms = notifications.sms_for_patient(p["id"])
    assert "potassium=6.8" in sms["text"]
