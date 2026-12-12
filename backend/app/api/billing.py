from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..deps import get_current_user, require_admin
from ..models import Coupon, Invoice, RepairJob, Subscription, User
from ..services.billing import (
    PaymentError, create_razorpay_order, invoice_out, pricing, reprice_if_needed, verify_razorpay_signature,
)
from ..services.coupons import CouponError, coupon_out, discount_for, find_valid, normalize
from ..services.events import audit
from ..services.receipts import email_invoice_receipt, gst_split, invoice_pdf
from ..services.jobs import add_event, job_notify

router = APIRouter(prefix="/api/billing", tags=["billing"])
settings = get_settings()


class VerifyIn(BaseModel):
    razorpay_order_id: str = Field(max_length=100)
    razorpay_payment_id: str = Field(max_length=100)
    razorpay_signature: str = Field(max_length=200)


def _owned(db: Session, invoice_id: int, user: User) -> Invoice:
    inv = db.get(Invoice, invoice_id)
    if not inv or inv.owner_id != user.id:
        raise HTTPException(404, "Invoice not found")
    return inv


def _mark_paid(db: Session, inv: Invoice, user: User, payment_id: str, mode: str) -> None:
    inv.status, inv.provider_payment_id, inv.paid_at, inv.payment_mode = "paid", payment_id, datetime.now(timezone.utc), mode
    db.commit()
    job = db.get(RepairJob, inv.job_id)
    label = {"test": "Test payment recorded (no money charged)", "coupon": "Fully covered by coupon"}.get(
        mode, f"Payment received via Razorpay ({payment_id})")
    add_event(db, job, f"{label}: {inv.currency} {inv.amount_due:,} for invoice {inv.number}. Deliverables unlocked.",
              level="success", stage="PAYMENT")
    audit(db, "billing.paid", user.id, "invoice", inv.number, {"mode": mode, "amount": inv.amount_due, "payment_id": payment_id},
          security=True)
    job_notify(db, job, f"Payment confirmed for {job.id}", "Download the verified patch or open a pull request.", "success")
    email_invoice_receipt(db, inv)


@router.get("/pricing")
def get_pricing():
    return pricing()


@router.get("/invoices")
def list_invoices(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = [reprice_if_needed(db, r) for r in db.query(Invoice).filter(Invoice.owner_id == user.id).order_by(Invoice.id.desc()).all()]
    titles = {j.id: (j.issue.title if j.issue else "Security dependency upgrade")
              for j in db.query(RepairJob).filter(RepairJob.id.in_([r.job_id for r in rows])).all()}
    paid = sum(r.amount_due for r in rows if r.status == "paid")
    due = sum(r.amount_due for r in rows if r.status == "pending")
    return {"payment_mode": settings.payment_mode, "currency": settings.payment_currency, "total_paid": paid,
            "total_due": due, "invoices": [invoice_out(r) | {"title": titles.get(r.job_id, "")} for r in rows]}


@router.post("/invoices/{invoice_id}/checkout")
def checkout(invoice_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    inv = reprice_if_needed(db, _owned(db, invoice_id, user))
    if inv.status != "pending":
        raise HTTPException(409, f"Invoice is already {inv.status}")
    if settings.payment_mode == "test":
        return {"mode": "test", "invoice": invoice_out(inv),
                "message": "Test payment mode: Razorpay keys are not configured, so no real money will be charged."}
    try:
        order = create_razorpay_order(inv)
    except PaymentError as e:
        raise HTTPException(502, str(e))
    inv.provider_order_id = order["id"]
    db.commit()
    return {"mode": "razorpay", "key_id": settings.razorpay_key_id, "order_id": order["id"], "amount": order["amount"],
            "currency": order["currency"], "name": "Fix Delivery", "description": f"Verified fix {inv.job_id}",
            "prefill": {"name": user.full_name, "email": user.email}, "invoice": invoice_out(inv)}


@router.post("/invoices/{invoice_id}/verify")
def verify(invoice_id: int, body: VerifyIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    inv = _owned(db, invoice_id, user)
    if settings.payment_mode != "razorpay":
        raise HTTPException(400, "Razorpay is not configured")
    if inv.status == "paid":
        return invoice_out(inv)
    if body.razorpay_order_id != inv.provider_order_id or not verify_razorpay_signature(
            body.razorpay_order_id, body.razorpay_payment_id, body.razorpay_signature):
        audit(db, "billing.signature_invalid", user.id, "invoice", inv.number, security=True)
        raise HTTPException(400, "Payment signature could not be verified")
    _mark_paid(db, inv, user, body.razorpay_payment_id, "razorpay")
    return invoice_out(inv)


@router.post("/invoices/{invoice_id}/pay-test")
def pay_test(invoice_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    inv = _owned(db, invoice_id, user)
    if settings.payment_mode != "test":
        raise HTTPException(400, "Test payments are disabled because real payments (Razorpay) are configured")
    if inv.status != "pending":
        raise HTTPException(409, f"Invoice is already {inv.status}")
    _mark_paid(db, inv, user, "test_" + inv.number, "test")
    return invoice_out(inv)


@router.get("/admin/invoices")
def admin_invoices(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.query(Invoice).order_by(Invoice.id.desc()).limit(300).all()
    emails = {u.id: u.email for u in db.query(User).all()}
    return {"revenue": sum(r.amount_due for r in rows if r.status == "paid" and r.payment_mode == "razorpay"),
            "test_payments": sum(1 for r in rows if r.status == "paid" and r.payment_mode == "test"),
            "outstanding": sum(r.amount_due for r in rows if r.status == "pending"),
            "invoices": [invoice_out(r) | {"owner_email": emails.get(r.owner_id)} for r in rows]}


# ------------------------------------------------------------------ receipts (GST PDF)
@router.get("/invoices/{invoice_id}/pdf")
def invoice_pdf_download(invoice_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    inv = db.get(Invoice, invoice_id)
    if not inv or (inv.owner_id != user.id and user.role != "admin"):
        raise HTTPException(404, "Invoice not found")
    return Response(invoice_pdf(db, inv), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{inv.number}.pdf"'})


# ------------------------------------------------------------------ coupons
class CouponIn(BaseModel):
    code: str = Field(min_length=1, max_length=40)


class ValidateIn(CouponIn):
    target: str = Field("fixes", pattern="^(fixes|subscriptions)$")
    amount: int = Field(ge=0, le=10_000_000)


@router.post("/coupons/validate")
def validate_coupon(body: ValidateIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        c = find_valid(db, body.code, body.target, user.id)
    except CouponError as e:
        raise HTTPException(400, str(e))
    d = discount_for(c, body.amount)
    return {"code": c.code, "description": c.description, "discount": d, "final": body.amount - d}


@router.post("/invoices/{invoice_id}/coupon")
def apply_coupon(invoice_id: int, body: CouponIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    inv = reprice_if_needed(db, _owned(db, invoice_id, user))
    if inv.status != "pending":
        raise HTTPException(409, f"Invoice is already {inv.status}")
    if inv.coupon_code:
        raise HTTPException(409, f"Coupon {inv.coupon_code} is already applied to this invoice")
    try:
        c = find_valid(db, body.code, "fixes", user.id)
    except CouponError as e:
        raise HTTPException(400, str(e))
    base = inv.list_amount - inv.discount_amount
    inv.coupon_code, inv.coupon_discount = c.code, discount_for(c, base)
    inv.amount_due, inv.provider_order_id = base - inv.coupon_discount, None
    c.used_count += 1
    db.commit()
    audit(db, "billing.coupon_applied", user.id, "invoice", inv.number, {"code": c.code, "discount": inv.coupon_discount})
    if inv.amount_due <= 0:
        _mark_paid(db, inv, user, f"coupon_{c.code}", "coupon")
    return invoice_out(inv)


class CouponCreate(BaseModel):
    code: str = Field(min_length=3, max_length=40)
    description: str = Field("", max_length=200)
    percent_off: int = Field(0, ge=0, le=100)
    flat_off: int = Field(0, ge=0, le=10_000_000)
    applies_to: str = Field("all", pattern="^(all|fixes|subscriptions)$")
    max_uses: int = Field(0, ge=0, le=1_000_000)
    expires_at: datetime | None = None


@router.get("/admin/coupons")
def admin_coupons(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    return [coupon_out(c) for c in db.query(Coupon).order_by(Coupon.id.desc()).all()]


@router.post("/admin/coupons", status_code=201)
def admin_create_coupon(body: CouponCreate, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    import re

    code = normalize(body.code)
    if not re.fullmatch(r"[A-Z0-9_-]{3,40}", code):
        raise HTTPException(422, "Use 3-40 letters, digits, - or _")
    if not body.percent_off and not body.flat_off:
        raise HTTPException(422, "Set a percent or a flat rupee discount")
    if db.query(Coupon).filter(Coupon.code == code).first():
        raise HTTPException(409, "A coupon with this code already exists")
    c = Coupon(code=code, description=body.description, percent_off=body.percent_off, flat_off=body.flat_off,
               applies_to=body.applies_to, max_uses=body.max_uses, expires_at=body.expires_at)
    db.add(c)
    db.commit()
    audit(db, "billing.coupon_created", admin.id, "coupon", code, security=True)
    return coupon_out(c)


@router.post("/admin/coupons/{coupon_id}/toggle")
def admin_toggle_coupon(coupon_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    c = db.get(Coupon, coupon_id)
    if not c:
        raise HTTPException(404, "Coupon not found")
    c.active = not c.active
    db.commit()
    return coupon_out(c)


# ------------------------------------------------------------------ earnings (admin)
@router.get("/admin/earnings")
def admin_earnings(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Money actually received. Prepaid-fix invoices are not counted twice (the prepaid purchase is the income)."""
    from ..api.subscriptions import PLANS

    now = datetime.now(timezone.utc)
    months = []
    y, m = now.year, now.month
    for _ in range(12):
        months.append(f"{y:04d}-{m:02d}")
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    months.reverse()
    by_month = {k: {"month": k, "fixes": 0, "subscriptions": 0, "prepaid": 0, "test": 0} for k in months}
    by_tier = {t: {"tier": t, "amount": 0, "count": 0} for t in ("express", "standard", "planned")}
    by_plan: dict[str, dict] = {}
    real_total = test_total = coupons = 0
    gst = 0.0

    for inv in db.query(Invoice).filter(Invoice.status == "paid").all():
        if inv.payment_mode == "prepaid":
            continue
        key = f"{(inv.paid_at or inv.created_at):%Y-%m}"
        coupons += inv.coupon_discount or 0
        if inv.payment_mode == "test":
            test_total += inv.amount_due
            if key in by_month:
                by_month[key]["test"] += inv.amount_due
            continue
        real_total += inv.amount_due
        gst += gst_split(inv.amount_due)["gst"]
        if key in by_month:
            by_month[key]["fixes"] += inv.amount_due
        if inv.tier in by_tier:
            by_tier[inv.tier]["amount"] += inv.amount_due
            by_tier[inv.tier]["count"] += 1

    for s in db.query(Subscription).filter(Subscription.status.in_(["active", "expired"])).all():
        key = f"{(s.starts_at or s.created_at):%Y-%m}"
        plan = PLANS.get(s.plan, {"name": s.plan, "kind": "subscription"})
        coupons += s.coupon_discount or 0
        real_total += s.amount
        gst += gst_split(s.amount)["gst"]
        is_pack = plan["kind"] == "fix_pack"
        if key in by_month:
            by_month[key]["prepaid" if is_pack else "subscriptions"] += s.amount
        if is_pack and plan.get("tier") in by_tier:
            by_tier[plan["tier"]]["amount"] += s.amount
            by_tier[plan["tier"]]["count"] += s.services
        else:
            row = by_plan.setdefault(s.plan, {"plan": s.plan, "name": plan["name"], "amount": 0, "count": 0})
            row["amount"] += s.amount
            row["count"] += 1

    pending_upi = db.query(Subscription).filter(Subscription.status == "pending_verification").count()
    return {"currency": settings.payment_currency, "total_received": real_total, "gst_included": round(gst, 2),
            "test_payments": test_total, "coupon_discounts": coupons, "pending_upi_verifications": pending_upi,
            "outstanding": sum(i.amount_due for i in db.query(Invoice).filter(Invoice.status == "pending").all()),
            "by_month": list(by_month.values()), "by_tier": list(by_tier.values()), "by_plan": list(by_plan.values())}
