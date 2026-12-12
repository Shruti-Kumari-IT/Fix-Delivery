"""Invoices for consultations and lab tests."""
from ..core import store
from ..core.records import add_audit, new_record

PRICES = {"consultation": 500, "blood_test": 350, "xray": 900, "mri": 6500}


def create_invoice(patient_id: int, items: list[str], actor: str = "billing") -> dict:
    inv = new_record("invoice", patient_id=patient_id)
    inv["lines"] = []
    for it in items:
        inv["lines"].append({"item": it, "price": PRICES[it]})
    if any(PRICES[i] >= 5000 for i in items):
        inv["tags"].append("high-value")
    add_audit(inv, actor, "invoiced")
    inv["total"] = sum(line["price"] for line in inv["lines"])
    return store.save(inv)
