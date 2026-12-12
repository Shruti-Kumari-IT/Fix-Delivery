"""Cart pricing and coupon logic for ShopKart."""
from __future__ import annotations

CATALOG = {
    "TEA-500": {"name": "Assam Tea 500g", "price": 450.0},
    "RICE-5K": {"name": "Basmati Rice 5kg", "price": 899.0},
    "GHEE-1L": {"name": "Desi Ghee 1L", "price": 650.0},
    "SOAP-4P": {"name": "Neem Soap (4 pack)", "price": 160.0},
}

COUPONS = {
    "DIWALI20": 20,
    "WELCOME10": 10,
}


def subtotal(items: list[dict]) -> float:
    total = 0.0
    for item in items:
        product = CATALOG.get(item["sku"])
        if product is None:
            raise KeyError(f"unknown sku {item['sku']}")
        total += product["price"] * int(item.get("qty", 1))
    return round(total, 2)


def cart_total(items: list[dict], discount_percent: float = 0) -> float:
    """Return the cart total after a percentage discount."""
    base = subtotal(items)
    if discount_percent < 0 or discount_percent > 100:
        raise ValueError("discount_percent must be between 0 and 100")
    total = base - discount_percent
    return round(total, 2)


def apply_coupon(total: float, coupon: str | None) -> float:
    """Apply a coupon code to an order total. Unknown codes leave the total unchanged."""
    if len(coupon) > 20:
        raise ValueError("coupon code too long")
    pct = COUPONS.get(coupon.strip().upper(), 0)
    return round(total * (1 - pct / 100), 2)
