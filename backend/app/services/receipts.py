"""GST tax invoices / payment receipts as PDF (fpdf2), downloadable and emailed after payment.

Listed prices are GST-inclusive. The PDF shows the taxable value and the CGST + SGST split
(intra-state supply) at settings.gst_rate. The seller GSTIN is printed when configured.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from fpdf import FPDF
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Invoice, RepairJob, Subscription, User

settings = get_settings()
log = logging.getLogger("fixdelivery.receipts")

NAVY, BLUE, MUTED = (10, 16, 40), (47, 107, 255), (100, 116, 139)


def _t(s: object) -> str:
    """Core PDF fonts are Latin-1: replace anything else (e.g. the rupee sign) safely."""
    return str(s).replace("₹", "Rs.").replace("–", "-").replace("—", "-").encode("latin-1", "replace").decode("latin-1")


def money(v: float) -> str:
    return f"Rs. {v:,.2f}"


def gst_split(total: int) -> dict:
    rate = max(0, settings.gst_rate)
    taxable = round(total * 100 / (100 + rate), 2) if rate else float(total)
    gst = round(total - taxable, 2)
    return {"rate": rate, "taxable": taxable, "gst": gst, "cgst": round(gst / 2, 2), "sgst": round(gst - round(gst / 2, 2), 2)}


def _aware(d: datetime | None) -> datetime | None:
    return d.replace(tzinfo=timezone.utc) if d and d.tzinfo is None else d


def build_pdf(*, title: str, number: str, issued: datetime, customer: User, lines: list[tuple[str, str]],
              total: int, status: str, payment: str, notes: list[str]) -> bytes:
    pdf = FPDF(format="A4")
    pdf.set_auto_page_break(True, 18)
    pdf.add_page()
    pdf.set_fill_color(*NAVY)
    pdf.rect(0, 0, 210, 34, "F")
    pdf.set_xy(14, 10)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 20)
    pdf.cell(0, 9, _t(settings.business_name))
    pdf.set_xy(14, 20)
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(0, 5, _t("Verified software repair, delivered with proof"))
    pdf.set_xy(120, 10)
    pdf.set_font("Helvetica", "B", 14)
    pdf.cell(76, 8, _t(title), align="R")
    pdf.set_xy(120, 19)
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(76, 5, _t(f"No. {number}"), align="R")
    pdf.set_xy(120, 24)
    pdf.cell(76, 5, _t(f"Date: {issued:%d %b %Y}"), align="R")

    pdf.set_text_color(15, 23, 42)
    pdf.set_xy(14, 44)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(90, 5, "Billed by")
    pdf.set_xy(110, 44)
    pdf.cell(86, 5, "Billed to")
    pdf.set_font("Helvetica", "", 9)
    seller = [settings.business_name, settings.support_name, settings.support_email]
    if settings.business_address:
        seller.append(settings.business_address)
    seller.append(f"GSTIN: {settings.gstin}" if settings.gstin else "GSTIN: (not provided)")
    buyer = [customer.full_name or customer.email, customer.company, customer.email]
    y0 = 50
    for i, line in enumerate(seller):
        pdf.set_xy(14, y0 + i * 5)
        pdf.multi_cell(90, 5, _t(line))
    for i, line in enumerate([b for b in buyer if b]):
        pdf.set_xy(110, y0 + i * 5)
        pdf.cell(86, 5, _t(line))

    y = y0 + max(len(seller), 3) * 5 + 8
    pdf.set_xy(14, y)
    pdf.set_fill_color(238, 242, 255)
    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(130, 8, "  Description", fill=True)
    pdf.cell(52, 8, "Amount  ", fill=True, align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    for desc, amount in lines:
        pdf.set_x(14)
        pdf.cell(130, 7, _t("  " + desc), border="B")
        pdf.cell(52, 7, _t(amount + "  "), border="B", align="R", new_x="LMARGIN", new_y="NEXT")

    g = gst_split(total)
    pdf.ln(3)
    for label, val, bold in ((f"Taxable value", money(g["taxable"]), False),
                             (f"CGST @ {g['rate'] / 2:g}%", money(g["cgst"]), False),
                             (f"SGST @ {g['rate'] / 2:g}%", money(g["sgst"]), False),
                             ("Total (GST inclusive)", money(total), True)):
        pdf.set_x(100)
        pdf.set_font("Helvetica", "B" if bold else "", 10 if bold else 9)
        pdf.cell(44, 7, _t(label))
        pdf.cell(52, 7, _t(val + "  "), align="R", new_x="LMARGIN", new_y="NEXT")

    pdf.ln(4)
    pdf.set_x(14)
    paid = status in ("paid", "active")
    pdf.set_fill_color(*((220, 252, 231) if paid else (254, 243, 199)))
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(182, 9, _t(f"  Status: {'PAID' if paid else status.replace('_', ' ').upper()}    {payment}"), fill=True,
             new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)
    pdf.set_text_color(*MUTED)
    pdf.set_font("Helvetica", "", 8)
    for n in notes + ["This is a computer-generated document and does not need a signature.",
                      f"Any query? Contact {settings.support_name}, {settings.support_email}"]:
        pdf.set_x(14)
        pdf.multi_cell(182, 4.5, _t(n))
    return bytes(pdf.output())


def _payment_text(mode: str, ref: str | None, paid_at: datetime | None) -> str:
    when = f" on {_aware(paid_at):%d %b %Y}" if paid_at else ""
    return {"razorpay": f"via Razorpay ({ref}){when}", "prepaid": f"with a prepaid fix{when}",
            "test": f"test payment, no money charged{when}", "upi_qr": f"via UPI (UTR {ref}){when}",
            "coupon": f"fully covered by a coupon{when}"}.get(mode, f"{mode}{when}")


def invoice_pdf(db: Session, inv: Invoice) -> bytes:
    user = db.get(User, inv.owner_id)
    job = db.get(RepairJob, inv.job_id)
    title_ = job.issue.title if job and job.issue else "Security dependency upgrade"
    lines = [(f"Verified fix {inv.job_id}: {title_[:60]}", money(inv.list_amount)),
             (f"Delivery tier: {inv.tier.capitalize()}", "")]
    if inv.discount_amount:
        lines.append(("Late delivery guarantee (50%)", "- " + money(inv.discount_amount)))
    if inv.coupon_discount:
        lines.append((f"Coupon {inv.coupon_code}", "- " + money(inv.coupon_discount)))
    notes = [inv.discount_reason] if inv.discount_reason else []
    return build_pdf(title="TAX INVOICE" if inv.status == "paid" else "INVOICE", number=inv.number,
                     issued=_aware(inv.paid_at or inv.created_at), customer=user, lines=lines, total=inv.amount_due,
                     status=inv.status, payment=_payment_text(inv.payment_mode, inv.provider_payment_id, inv.paid_at)
                     if inv.status == "paid" else "", notes=notes)


def sub_number(s: Subscription) -> str:
    return f"FDS-{_aware(s.created_at):%Y%m}-{s.id:05d}"


def subscription_pdf(db: Session, s: Subscription) -> bytes:
    from ..api.subscriptions import PLANS, plan_price

    user = db.get(User, s.owner_id)
    plan = PLANS.get(s.plan, {"name": s.plan, "kind": "subscription"})
    unit = plan_price(s.plan)
    if plan["kind"] == "fix_pack":
        lines = [(f"{plan['name']} x {s.services}", money(unit * s.services))]
    else:
        lines = [(f"{plan['name']}: {s.services} service(s) x {s.months} month(s)", money(unit * s.services * s.months))]
    if s.coupon_discount:
        lines.append((f"Coupon {s.coupon_code}", "- " + money(s.coupon_discount)))
    notes = [f"Valid {(_aware(s.starts_at)):%d %b %Y} to {(_aware(s.ends_at)):%d %b %Y}."] if s.starts_at and s.ends_at else []
    return build_pdf(title="TAX INVOICE" if s.status == "active" else "PAYMENT ADVICE", number=sub_number(s),
                     issued=_aware(s.starts_at or s.created_at), customer=user, lines=lines, total=s.amount,
                     status=s.status, payment=_payment_text(s.method, s.reference, s.starts_at) if s.status == "active" else "",
                     notes=notes)


def email_invoice_receipt(db: Session, inv: Invoice) -> None:
    try:
        user = db.get(User, inv.owner_id)
        from . import email as mailer

        mailer.send(user.email, f"[Fix Delivery] Payment receipt {inv.number}", "Payment received, thank you!",
                    [f"We received {inv.currency} {inv.amount_due:,} for verified fix {inv.job_id}.",
                     "Your GST tax invoice is attached as a PDF. The patched project and pull request are now unlocked."],
                    button=("Open repair job", f"{settings.app_base_url.rstrip('/')}/app/jobs/{inv.job_id}"),
                    attachments=[(f"{inv.number}.pdf", invoice_pdf(db, inv), "application/pdf")])
    except Exception:  # a receipt email must never break a payment
        log.exception("Could not email receipt for %s", inv.number)


def email_subscription_receipt(db: Session, s: Subscription) -> None:
    try:
        from . import email as mailer
        from ..api.subscriptions import PLANS

        user = db.get(User, s.owner_id)
        mailer.send(user.email, f"[Fix Delivery] Payment receipt {sub_number(s)}", f"{PLANS[s.plan]['name']} is active",
                    [f"We received {s.currency} {s.amount:,}. Your GST tax invoice is attached as a PDF."],
                    button=("Open billing", f"{settings.app_base_url.rstrip('/')}/app/billing"),
                    attachments=[(f"{sub_number(s)}.pdf", subscription_pdf(db, s), "application/pdf")])
    except Exception:
        log.exception("Could not email subscription receipt %s", s.id)
