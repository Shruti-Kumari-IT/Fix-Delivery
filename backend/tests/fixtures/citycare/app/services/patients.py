"""Patient registration."""
from ..core import store
from ..core.records import add_audit, new_record


def register(name: str, phone: str, allergies: list[str] | None = None, actor: str = "reception") -> dict:
    p = new_record("patient", name=name, phone=phone)
    for a in allergies or []:
        p["alerts"].append(f"ALLERGY: {a}")
    add_audit(p, actor, "registered")
    return store.save(p)


def get(patient_id: int) -> dict | None:
    return store.get("patient", patient_id)
