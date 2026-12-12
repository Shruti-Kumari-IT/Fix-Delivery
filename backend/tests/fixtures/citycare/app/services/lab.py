"""Lab orders and results."""
from ..core import store
from ..core.records import add_audit, new_record

CRITICAL_LIMITS = {"potassium": (3.0, 6.0), "glucose": (54, 400)}


def order_test(patient_id: int, test: str, actor: str = "doctor") -> dict:
    order = new_record("lab_order", patient_id=patient_id, test=test, result=None)
    add_audit(order, actor, "ordered")
    return store.save(order)


def record_result(order_id: int, value: float, actor: str = "lab") -> dict:
    order = store.get("lab_order", order_id)
    order["result"] = value
    low, high = CRITICAL_LIMITS.get(order["test"], (float("-inf"), float("inf")))
    if not low <= value <= high:
        order["alerts"].append(f"CRITICAL {order['test']}={value}")
    add_audit(order, actor, "resulted")
    return order
