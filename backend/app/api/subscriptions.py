"""Monthly subscriptions paid by UPI QR code (manually verified) or Razorpay (signature verified)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..deps import get_current_user, require_admin
from ..models import Subscription, User
from ..services import email as mailer
from ..services.billing import TIER_LABEL, PaymentError, credits_used, tier_price, verify_razorpay_signature
from ..services.coupons import CouponError, discount_for, find_valid
from ..services.events import audit, notify
from ..services.receipts import email_subscription_receipt, sub_number, subscription_pdf

router = APIRouter(prefix="/api/billing", tags=["subscriptions"])
settings = get_settings()

PLANS = {
    "fix_patch": {"name": "Fix + Patch", "description": "Unlimited triage, Standard-tier fixes and nightly security patches.",
                  "features": ["Unlimited free triage", "Standard (24 h) delivery on every fix", "Nightly security patch checks",
                               "Verified pull requests", "Priority support"]},
    "patch_guard": {"name": "Patch Guard", "description": "Security patching only, delivered as verified upgrades.",
                    "features": ["Nightly vulnerability scans", "Dependency upgrades tested in Error Twins",
                                 "Weekly upgrade deliveries", "Security reports"]},
}
for _k in ("fix_patch", "patch_guard"):
    PLANS[_k]["kind"] = "subscription"
# Prepaid fixes: what the "Choose Express / Standard / Planned" buttons sell. One credit = one verified fix of that tier.
for _t in ("express", "standard", "planned"):
    PLANS[f"fix_{_t}"] = {
        "kind": "fix_pack", "tier": _t, "name": f"{TIER_LABEL[_t].split(' (')[0]} fix (prepaid)",
        "description": f"Prepaid {TIER_LABEL[_t]} verified fix. Used automatically when you approve a verified {_t} fix.",
        "features": ["Valid for 12 months", "Used only when a fix is verified and you approve it",
                     "Not reproduced? Your credit is not used", "Late delivery: 50% refunded"]}
PlanId = Literal["fix_patch", "patch_guard", "fix_express", "fix_standard", "fix_planned"]
QR_DIR = Path(settings.storage_dir).parent / "payment"
QR_EXT = {b"\x89PNG\r\n\x1a\n": ".png", b"\xff\xd8\xff": ".jpg", b"RIFF": ".webp"}


def plan_price(plan: str) -> int:
    if plan.startswith("fix_") and plan != "fix_patch":
        return tier_price(plan[4:])
    return settings.price_sub_fix_patch if plan == "fix_patch" else settings.price_sub_patch_guard


def qr_file() -> Path | None:
    for ext in (".png", ".jpg", ".webp"):
        p = QR_DIR / f"upi-qr{ext}"
        if p.exists():
            return p
    return None


def sub_out(s: Subscription, email: str | None = None, db: Session | None = None) -> dict:
    iso = lambda d: (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).isoformat() if d else None  # noqa: E731
    return {"id": s.id, "plan": s.plan, "plan_name": PLANS[s.plan]["name"], "services": s.services, "months": s.months,
            "amount": s.amount, "currency": s.currency, "method": s.method, "reference": s.reference, "status": s.status,
            "admin_note": s.admin_note, "starts_at": iso(s.starts_at), "ends_at": iso(s.ends_at),
            "created_at": iso(s.created_at), "owner_email": email, "coupon_code": s.coupon_code,
            "coupon_discount": s.coupon_discount or 0, "number": sub_number(s), "kind": PLANS[s.plan]["kind"],
            "credits_left": (s.services - credits_used(db, s.id)) if db is not None and PLANS[s.plan]["kind"] == "fix_pack" else None}


def _activate(s: Subscription) -> None:
    now = datetime.now(timezone.utc)
    days = 365 if PLANS[s.plan]["kind"] == "fix_pack" else 30 * s.months
    s.status, s.starts_at, s.ends_at = "active", now, now + timedelta(days=days)


class SubscribeIn(BaseModel):
    plan: PlanId
    services: int = Field(1, ge=1, le=100)
    months: int = Field(1, ge=1, le=12)
    method: Literal["upi_qr", "razorpay"]
    reference: str = Field("", max_length=100)
    coupon: str = Field("", max_length=40)


class VerifyIn(BaseModel):
    razorpay_order_id: str = Field(max_length=100)
    razorpay_payment_id: str = Field(max_length=100)
    razorpay_signature: str = Field(max_length=200)


@router.get("/plans")
def plans():
    return {"currency": settings.payment_currency,
            "plans": [{"plan": k, **v, "price_per_service": plan_price(k)} for k, v in PLANS.items()],
            "upi": {"qr_available": qr_file() is not None, "upi_id": settings.upi_id or None, "payee": settings.upi_payee_name},
            "razorpay_available": settings.payment_mode == "razorpay",
            "support": {"name": settings.support_name, "email": settings.support_email}}


@router.get("/qr")
def get_qr():
    f = qr_file()
    if not f:
        raise HTTPException(404, "No payment QR code has been uploaded yet")
    return FileResponse(f, headers={"Cache-Control": "no-cache"})


@router.post("/subscriptions", status_code=201)
def subscribe(body: SubscribeIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if PLANS[body.plan]["kind"] == "fix_pack":
        body.months = 1
    amount = plan_price(body.plan) * body.services * body.months
    coupon = None
    if body.coupon.strip():
        try:
            coupon = find_valid(db, body.coupon, "fixes" if PLANS[body.plan]["kind"] == "fix_pack" else "subscriptions", user.id)
        except CouponError as e:
            raise HTTPException(400, str(e))
    cdisc = discount_for(coupon, amount) if coupon else 0
    amount -= cdisc
    s = Subscription(owner_id=user.id, plan=body.plan, services=body.services, months=body.months, amount=amount,
                     currency=settings.payment_currency, method=body.method,
                     coupon_code=coupon.code if coupon else None, coupon_discount=cdisc)
    if coupon:
        coupon.used_count += 1
    if amount <= 0:  # fully covered by a coupon: nothing to pay or verify
        s.method, s.reference = "coupon", coupon.code
        _activate(s)
        db.add(s)
        db.commit()
        audit(db, "subscription.coupon_free", user.id, "subscription", s.id, {"code": coupon.code}, security=True)
        email_subscription_receipt(db, s)
        return sub_out(s, db=db)
    if body.method == "upi_qr":
        if not qr_file() and not settings.upi_id:
            raise HTTPException(400, "UPI QR payments are not set up yet. Please contact support.")
        ref = body.reference.strip()
        if len(ref) < 6:
            raise HTTPException(422, "Enter the UPI transaction ID / UTR number shown in your payment app after paying")
        if db.query(Subscription).filter(Subscription.reference == ref).first():
            raise HTTPException(409, "This transaction ID has already been submitted")
        s.reference, s.status = ref, "pending_verification"
        db.add(s)
        db.commit()
        audit(db, "subscription.upi_submitted", user.id, "subscription", s.id, {"amount": amount, "utr": ref}, security=True)
        notify(db, user.id, "Subscription payment received for verification",
               f"We will activate {PLANS[s.plan]['name']} after confirming UPI transaction {ref}.", kind="info", link="/app/billing")
        mailer.send(settings.support_email, f"[Fix Delivery] New UPI subscription payment to verify ({ref})",
                    "Subscription payment awaiting verification",
                    [f"Customer: {user.full_name} <{user.email}>", (f"Plan: {PLANS[s.plan]['name']} x {s.services} fix(es)" if PLANS[s.plan]["kind"] == "fix_pack"
                      else f"Plan: {PLANS[s.plan]['name']} x {s.services} service(s) x {s.months} month(s)"),
                     f"Amount: {s.currency} {amount:,}", f"UPI transaction ID / UTR: {ref}",
                     "Check that this payment reached your account, then approve it in Admin > Subscriptions."],
                    button=("Open admin", f"{settings.app_base_url.rstrip('/')}/app/admin"))
        return sub_out(s)
    if settings.payment_mode != "razorpay":
        raise HTTPException(400, "Online payment is not configured. Use the UPI QR code instead.")
    from ..services.billing import httpx  # reuse the configured HTTP client module

    try:
        r = httpx.post("https://api.razorpay.com/v1/orders", auth=(settings.razorpay_key_id, settings.razorpay_key_secret),
                       json={"amount": amount * 100, "currency": s.currency, "receipt": f"sub-{user.id}-{int(datetime.now().timestamp())}",
                             "notes": {"plan": body.plan, "services": body.services}}, timeout=20)
        if r.status_code >= 400:
            raise PaymentError(f"Razorpay error {r.status_code}: {r.text[:200]}")
    except (httpx.HTTPError, PaymentError) as e:
        raise HTTPException(502, str(e))
    order = r.json()
    s.provider_order_id = order["id"]
    db.add(s)
    db.commit()
    return sub_out(s) | {"razorpay": {"key_id": settings.razorpay_key_id, "order_id": order["id"], "amount": order["amount"],
                                      "currency": order["currency"], "name": "Fix Delivery",
                                      "description": PLANS[s.plan]["name"],
                                      "prefill": {"name": user.full_name, "email": user.email}}}


@router.post("/subscriptions/{sub_id}/verify")
def verify_sub(sub_id: int, body: VerifyIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    s = db.get(Subscription, sub_id)
    if not s or s.owner_id != user.id:
        raise HTTPException(404, "Subscription not found")
    if s.status == "active":
        return sub_out(s)
    if body.razorpay_order_id != s.provider_order_id or not verify_razorpay_signature(
            body.razorpay_order_id, body.razorpay_payment_id, body.razorpay_signature):
        raise HTTPException(400, "Payment signature could not be verified")
    s.reference = body.razorpay_payment_id
    _activate(s)
    db.commit()
    audit(db, "subscription.paid_razorpay", user.id, "subscription", s.id, {"payment_id": s.reference}, security=True)
    email_subscription_receipt(db, s)
    notify(db, user.id, "Subscription active", f"{PLANS[s.plan]['name']} is active until {s.ends_at:%d %b %Y}.", kind="success",
           link="/app/billing")
    return sub_out(s)


@router.get("/subscriptions")
def my_subscriptions(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.query(Subscription).filter(Subscription.owner_id == user.id).order_by(Subscription.id.desc()).all()
    now = datetime.now(timezone.utc)
    for r in rows:
        if r.status == "active" and r.ends_at and (r.ends_at if r.ends_at.tzinfo else r.ends_at.replace(tzinfo=timezone.utc)) < now:
            r.status = "expired"
    db.commit()
    return [sub_out(r, db=db) for r in rows]


# ------------------------------------------------------------------ admin
@router.get("/admin/subscriptions")
def admin_subs(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    emails = {u.id: u.email for u in db.query(User).all()}
    return [sub_out(s, emails.get(s.owner_id), db) for s in db.query(Subscription).order_by(Subscription.id.desc()).all()]


@router.post("/admin/subscriptions/{sub_id}/{decision}")
def admin_decide(sub_id: int, decision: Literal["approve", "reject"], body: dict | None = None,
                 admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    s = db.get(Subscription, sub_id)
    if not s:
        raise HTTPException(404, "Subscription not found")
    if s.status != "pending_verification":
        raise HTTPException(409, f"Subscription is {s.status}")
    s.admin_note = str((body or {}).get("note", ""))[:500]
    if decision == "approve":
        _activate(s)
    else:
        s.status = "rejected"
    db.commit()
    owner = db.get(User, s.owner_id)
    audit(db, f"subscription.{decision}d", admin.id, "subscription", s.id, {"utr": s.reference}, security=True)
    title = "Subscription active" if decision == "approve" else "Subscription payment could not be verified"
    msg = (f"{PLANS[s.plan]['name']} is active until {s.ends_at:%d %b %Y}." if decision == "approve"
           else f"We could not find UPI transaction {s.reference}. {s.admin_note} Contact {settings.support_email}.")
    notify(db, s.owner_id, title, msg, kind="success" if decision == "approve" else "error", link="/app/billing")
    if owner and decision == "approve":
        email_subscription_receipt(db, s)
    elif owner:
        mailer.send(owner.email, f"[Fix Delivery] {title}", title, [msg],
                    button=("Open billing", f"{settings.app_base_url.rstrip('/')}/app/billing"))
    return sub_out(s, owner.email if owner else None)


@router.post("/admin/payment-qr")
async def upload_qr(file: UploadFile = File(...), admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    data = await file.read(3 * 1024 * 1024 + 1)
    if len(data) > 3 * 1024 * 1024:
        raise HTTPException(413, "QR image must be smaller than 3 MB")
    ext = next((e for magic, e in QR_EXT.items() if data.startswith(magic)), None)
    if not ext:
        raise HTTPException(400, "Upload a PNG, JPG or WEBP image of your UPI QR code")
    QR_DIR.mkdir(parents=True, exist_ok=True)
    for old in QR_DIR.glob("upi-qr.*"):
        old.unlink()
    (QR_DIR / f"upi-qr{ext}").write_bytes(data)
    audit(db, "billing.qr_uploaded", admin.id, "payment", "upi-qr", {"bytes": len(data)}, security=True)
    return {"ok": True}


@router.get("/subscriptions/{sub_id}/pdf")
def subscription_pdf_download(sub_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    s = db.get(Subscription, sub_id)
    if not s or (s.owner_id != user.id and user.role != "admin"):
        raise HTTPException(404, "Subscription not found")
    return Response(subscription_pdf(db, s), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{sub_number(s)}.pdf"'})
