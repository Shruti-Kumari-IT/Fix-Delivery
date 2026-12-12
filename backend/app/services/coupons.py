"""Discount coupons (e.g. STUDENT20) for fix invoices and subscriptions / prepaid fixes."""
from __future__ import annotations

import re
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from ..models import Coupon, Invoice, Subscription

CODE_RE = re.compile(r"^[A-Z0-9_-]{3,40}$")


class CouponError(ValueError):
    pass


def normalize(code: str) -> str:
    return (code or "").strip().upper()


def discount_for(c: Coupon, amount: int) -> int:
    d = round(amount * max(0, min(100, c.percent_off)) / 100) + max(0, c.flat_off)
    return max(0, min(amount, d))


def find_valid(db: Session, code: str, target: str, user_id: int) -> Coupon:
    """target: "fixes" (invoices and prepaid fixes) or "subscriptions"."""
    code = normalize(code)
    c = db.query(Coupon).filter(Coupon.code == code).first() if code else None
    if not c or not c.active:
        raise CouponError("This coupon code is not valid")
    exp = c.expires_at.replace(tzinfo=timezone.utc) if c.expires_at and c.expires_at.tzinfo is None else c.expires_at
    if exp and exp < datetime.now(timezone.utc):
        raise CouponError("This coupon has expired")
    if c.max_uses and c.used_count >= c.max_uses:
        raise CouponError("This coupon has reached its usage limit")
    if c.applies_to not in ("all", target):
        raise CouponError(f"This coupon is only valid for {c.applies_to}")
    used = (db.query(Invoice).filter(Invoice.owner_id == user_id, Invoice.coupon_code == code).count()
            + db.query(Subscription).filter(Subscription.owner_id == user_id, Subscription.coupon_code == code,
                                            Subscription.status != "rejected").count())
    if used:
        raise CouponError("You have already used this coupon")
    return c


def coupon_out(c: Coupon) -> dict:
    return {"id": c.id, "code": c.code, "description": c.description, "percent_off": c.percent_off, "flat_off": c.flat_off,
            "applies_to": c.applies_to, "max_uses": c.max_uses, "used_count": c.used_count, "active": c.active,
            "expires_at": c.expires_at.isoformat() if c.expires_at else None}


def seed_default(db: Session) -> None:
    if not db.query(Coupon).filter(Coupon.code == "STUDENT20").first():
        db.add(Coupon(code="STUDENT20", description="Student discount: 20% off", percent_off=20, applies_to="all"))
        db.commit()
