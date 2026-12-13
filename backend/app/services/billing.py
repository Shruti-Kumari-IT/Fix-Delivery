"""Pay-per-verified-fix billing.

Rules (from the delivery tiers):
- Triage is free. A customer pays only for a VERIFIED fix that they approved.
- The delivery clock starts when the bug is reproduced in the Error Twin. Express = 4 h, Standard = 24 h,
  Planned = 3 days. If the verified fix arrives after the promised time, 50% is refunded (discounted up front).
- Not reproduced: no invoice is ever created; the customer gets the root-cause report at no charge.

Payments go through Razorpay (UPI, cards, netbanking, wallets) when RAZORPAY_KEY_ID / RAZORPAY_KEY_SECRET are set.
Without keys the platform is in TEST payment mode: payments are recorded as test payments, no money moves.
"""
from __future__ import annotations

import hashlib
import hmac
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Invoice, RepairJob, Subscription

settings = get_settings()

TIER_HOURS = {"express": 4, "standard": 24, "planned": 72}
TIER_LABEL = {"express": "Express (4 hours)", "standard": "Standard (24 hours)", "planned": "Planned (3 days)"}


class PaymentError(RuntimeError):
    pass


def tier_price(tier: str) -> int:
    return {"express": settings.price_express, "standard": settings.price_standard,
            "planned": settings.price_planned}.get(tier, settings.price_standard)


def pricing() -> dict:
    return {
        "currency": settings.payment_currency,
        "payment_mode": settings.payment_mode,
        "tiers": [{"tier": t, "label": TIER_LABEL[t], "hours": TIER_HOURS[t], "price": tier_price(t)}
                  for t in ("express", "standard", "planned")],
        "rules": [
            "Triage is free. You only pay for a verified fix that you approved.",
            "The delivery clock starts when your bug is reproduced in an Error Twin.",
            "Delivered after the promised time? 50% is refunded automatically.",
            "Not reproduced? You get a root-cause report at no charge.",
        ],
        "support": {"name": settings.support_name, "email": settings.support_email},
    }


def _aware(dt: datetime | None) -> datetime | None:
    return dt.replace(tzinfo=timezone.utc) if dt and dt.tzinfo is None else dt


def delivery_window(job: RepairJob) -> dict:
    tier = job.issue.tier if job.issue else "planned"
    reproduced = next((e.created_at for e in job.events if e.status == "REPRODUCING" and e.level == "success"), None)
    delivered = next((e.created_at for e in job.events if e.status == "WAITING_FOR_APPROVAL"), None)
    reproduced, delivered = _aware(reproduced), _aware(delivered)
    promised = reproduced + timedelta(hours=TIER_HOURS.get(tier, 24)) if reproduced else None
    on_time = bool(promised and delivered and delivered <= promised)
    return {"tier": tier, "tier_label": TIER_LABEL.get(tier, tier), "reproduced_at": reproduced,
            "promised_by": promised, "delivered_at": delivered, "on_time": on_time if delivered else None}


def _next_number(db: Session) -> str:
    """Next free invoice number. Uses the highest number in use (not a row count), so numbers stay unique
    even after invoices of deleted projects are removed."""
    highest = 0
    for (num,) in db.query(Invoice.number).all():
        try:
            highest = max(highest, int(str(num).rsplit("-", 1)[-1]))
        except ValueError:
            continue
    return f"FDI-{datetime.now(timezone.utc):%Y%m}-{highest + 1:05d}"


def create_invoice(db: Session, job: RepairJob) -> Invoice:
    existing = db.query(Invoice).filter(Invoice.job_id == job.id).first()
    if existing:
        return existing
    w = delivery_window(job)
    list_amount = tier_price(w["tier"])
    discount, reason = 0, ""
    if w["delivered_at"] and w["on_time"] is False:
        discount = list_amount // 2
        reason = "Late delivery guarantee: delivered after the promised time, 50% refunded."
    inv = Invoice(number=_next_number(db), job_id=job.id, owner_id=job.owner_id, tier=w["tier"],
                  currency=settings.payment_currency, list_amount=list_amount, discount_amount=discount,
                  amount_due=list_amount - discount, discount_reason=reason, promised_by=w["promised_by"],
                  delivered_at=w["delivered_at"], on_time=bool(w["on_time"]), payment_mode=settings.payment_mode)
    if inv.amount_due <= 0:
        inv.status = "waived"
    else:
        pack = _apply_prepaid_credit(db, inv)
        if pack is not None and inv.discount_amount:
            from . import email as mailer  # local import: avoids a cycle at startup

            mailer.send(settings.support_email, f"[Fix Delivery] Refund due on {inv.number}", "Late-delivery refund due",
                        [f"Invoice {inv.number} was settled with prepaid fix #{pack.id} but delivered late.",
                         f"Refund {inv.currency} {inv.discount_amount:,} to the customer (UPI/Razorpay reference {pack.reference})."])
    db.add(inv)
    db.commit()
    if inv.status == "paid":
        from .receipts import email_invoice_receipt

        email_invoice_receipt(db, inv)
    return inv


def credits_used(db: Session | None, sub_id: int) -> int:
    if db is None:
        return 0
    return db.query(Invoice).filter(Invoice.provider_payment_id == f"credit:{sub_id}").count()


def _apply_prepaid_credit(db: Session, inv: Invoice) -> Subscription | None:
    """Settle the invoice with a prepaid fix of the same tier, if the customer bought one."""
    now = datetime.now(timezone.utc)
    packs = (db.query(Subscription).filter(Subscription.owner_id == inv.owner_id, Subscription.plan == f"fix_{inv.tier}",
                                           Subscription.status == "active").order_by(Subscription.id).all())
    for pack in packs:
        if pack.ends_at and _aware(pack.ends_at) < now:
            continue
        if credits_used(db, pack.id) < pack.services:
            inv.status, inv.paid_at, inv.payment_mode = "paid", now, "prepaid"
            inv.provider_payment_id = f"credit:{pack.id}"
            if inv.discount_amount:
                inv.discount_reason += f" {inv.currency} {inv.discount_amount:,} will be refunded to your original payment."
            return pack
    return None


def reprice_if_needed(db: Session, inv: Invoice) -> Invoice:
    """Unpaid invoices always follow the current tier price (e.g. after a price change)."""
    price = tier_price(inv.tier)
    if inv.status == "pending" and inv.list_amount != price:
        from ..models import Coupon
        from .coupons import discount_for

        inv.list_amount = price
        inv.discount_amount = price // 2 if not inv.on_time else 0
        c = db.query(Coupon).filter(Coupon.code == inv.coupon_code).first() if inv.coupon_code else None
        inv.coupon_discount = discount_for(c, price - inv.discount_amount) if c else 0
        inv.amount_due = price - inv.discount_amount - inv.coupon_discount
        inv.provider_order_id = None
        db.commit()
    return inv


def is_settled(db: Session, job: RepairJob) -> bool:
    inv = db.query(Invoice).filter(Invoice.job_id == job.id).first()
    return bool(inv and inv.status in ("paid", "waived"))


def create_razorpay_order(inv: Invoice) -> dict:
    try:
        r = httpx.post("https://api.razorpay.com/v1/orders", auth=(settings.razorpay_key_id, settings.razorpay_key_secret),
                       json={"amount": inv.amount_due * 100, "currency": inv.currency, "receipt": inv.number,
                             "notes": {"job_id": inv.job_id}}, timeout=20)
    except httpx.HTTPError as e:
        raise PaymentError(f"Could not reach Razorpay: {e}") from e
    if r.status_code >= 400:
        raise PaymentError(f"Razorpay error {r.status_code}: {r.text[:200]}")
    return r.json()


def verify_razorpay_signature(order_id: str, payment_id: str, signature: str) -> bool:
    expected = hmac.new(settings.razorpay_key_secret.encode(), f"{order_id}|{payment_id}".encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature or "")


def invoice_out(inv: Invoice | None) -> dict | None:
    if not inv:
        return None
    iso = lambda d: _aware(d).isoformat() if d else None  # noqa: E731
    return {"id": inv.id, "number": inv.number, "job_id": inv.job_id, "tier": inv.tier, "tier_label": TIER_LABEL.get(inv.tier, inv.tier),
            "currency": inv.currency, "list_amount": inv.list_amount, "discount_amount": inv.discount_amount,
            "amount_due": inv.amount_due, "discount_reason": inv.discount_reason, "promised_by": iso(inv.promised_by),
            "delivered_at": iso(inv.delivered_at), "on_time": inv.on_time, "status": inv.status,
            "payment_mode": inv.payment_mode, "provider_payment_id": inv.provider_payment_id,
            "paid_at": iso(inv.paid_at), "created_at": iso(inv.created_at), "coupon_code": inv.coupon_code,
            "coupon_discount": inv.coupon_discount or 0}
