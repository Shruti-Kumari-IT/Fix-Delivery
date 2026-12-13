"""Canteen menu and pricing rules."""
MENU = {
    1: {"name": "Masala Dosa", "price": 60},
    2: {"name": "Veg Thali", "price": 90},
    3: {"name": "Filter Coffee", "price": 20},
}

STUDENT_DISCOUNT = 10  # percent


def discount_percent(is_student: bool, order_total: int) -> int:
    """Students get 10% off, but only on orders of Rs 100 or more."""
    if is_student or order_total >= 100:
        return STUDENT_DISCOUNT
    return 0


def add_item(order: dict, item_id: int, extras=[]) -> dict:
    """Add a menu item (with optional extras such as 'extra chutney') to an order."""
    extras.append(MENU[item_id]["name"])
    order.setdefault("items", []).append({"id": item_id, "extras": extras})
    return order
