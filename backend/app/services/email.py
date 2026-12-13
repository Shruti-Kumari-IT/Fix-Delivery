"""Transactional email over SMTP (e.g. Gmail with an App Password).

If SMTP is not configured, messages are saved to backend/data/outbox/*.eml and logged, so nothing is
silently lost and the app keeps working in development.
"""
from __future__ import annotations

import html
import logging
import smtplib
import ssl
import threading
import uuid
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from pathlib import Path

from ..config import BACKEND_DIR, get_settings

settings = get_settings()
log = logging.getLogger("fixdelivery.email")
OUTBOX = Path(settings.storage_dir).parent / "outbox"


class EmailError(RuntimeError):
    pass


def _layout(title: str, body_html: str, button: tuple[str, str] | None = None) -> str:
    btn = ""
    if button:
        label, url = button
        btn = (f'<p style="margin:28px 0"><a href="{html.escape(url)}" style="background:linear-gradient(90deg,#2f6bff,#7c3aed);'
               f'background-color:#2f6bff;color:#fff;padding:12px 22px;border-radius:10px;text-decoration:none;font-weight:600">'
               f'{html.escape(label)}</a></p><p style="color:#64748b;font-size:12px">If the button does not work, open this link:<br>'
               f'<a href="{html.escape(url)}" style="color:#2f6bff;word-break:break-all">{html.escape(url)}</a></p>')
    return f"""<!doctype html><html><body style="margin:0;background:#f3f5fb;font-family:Segoe UI,Arial,sans-serif;color:#0f172a">
<div style="max-width:560px;margin:0 auto;padding:32px 16px">
 <div style="background:#0A1028;border-radius:16px 16px 0 0;padding:20px 28px;color:#fff;font-size:18px;font-weight:700">
  Fix<span style="color:#8fb1ff">Delivery</span></div>
 <div style="background:#fff;border-radius:0 0 16px 16px;padding:28px;border:1px solid #e2e8f0;border-top:0">
  <h2 style="margin:0 0 12px;font-size:20px">{html.escape(title)}</h2>{body_html}{btn}
  <hr style="border:0;border-top:1px solid #e2e8f0;margin:28px 0 16px">
  <p style="color:#64748b;font-size:12px;margin:0">Any query? Contact {html.escape(settings.support_name)} ·
   <a href="mailto:{html.escape(settings.support_email)}" style="color:#2f6bff">{html.escape(settings.support_email)}</a></p>
 </div></div></body></html>"""


def _build(to: str, subject: str, text: str, html_body: str) -> EmailMessage:
    msg = EmailMessage()
    sender = settings.smtp_from or settings.smtp_username or "noreply@fixdelivery.local"
    msg["From"] = formataddr(("Fix Delivery", sender))
    msg["To"] = to
    msg["Subject"] = subject
    msg["Message-ID"] = make_msgid(domain="fixdelivery")
    if settings.support_email:
        msg["Reply-To"] = settings.support_email
    msg.set_content(text)
    msg.add_alternative(html_body, subtype="html")
    return msg


def _deliver_brevo(msg: EmailMessage) -> None:
    import base64

    import httpx

    html_part, text_part = msg.get_body(("html",)), msg.get_body(("plain",))
    sender = settings.smtp_from or settings.smtp_username or settings.support_email
    payload = {
        "sender": {"name": "Fix Delivery", "email": sender},
        "to": [{"email": str(msg["To"])}],
        "subject": str(msg["Subject"]),
        "htmlContent": html_part.get_content() if html_part else None,
        "textContent": text_part.get_content() if text_part else None,
    }
    if settings.support_email:
        payload["replyTo"] = {"email": settings.support_email}
    att = [{"name": a.get_filename(), "content": base64.b64encode(a.get_payload(decode=True)).decode()} for a in msg.iter_attachments()]
    if att:
        payload["attachment"] = att
    try:
        r = httpx.post("https://api.brevo.com/v3/smtp/email", json={k: v for k, v in payload.items() if v is not None},
                       headers={"api-key": settings.brevo_api_key, "accept": "application/json"}, timeout=20)
    except httpx.HTTPError as e:
        log.error("Email to %s failed (Brevo): %s", msg["To"], e)
        raise EmailError(str(e)) from e
    if r.status_code >= 300:
        log.error("Email to %s failed (Brevo %s): %s", msg["To"], r.status_code, r.text[:300])
        raise EmailError(f"Brevo error {r.status_code}: {r.text[:200]}")
    log.info("Email sent to %s via Brevo: %s", msg["To"], msg["Subject"])


NO_MAIL_DOMAINS = {"fixdelivery.dev", "example.com", "example.org", "example.net"}
NO_MAIL_SUFFIXES = (".test", ".invalid", ".local", ".localhost", ".example")


def deliverable(address: str) -> bool:
    """False for built-in demo/test accounts, whose domains have no mailbox: sending would only bounce back."""
    domain = str(address or "").rsplit("@", 1)[-1].strip().lower().rstrip(">")
    return bool(domain) and domain not in NO_MAIL_DOMAINS and not domain.endswith(NO_MAIL_SUFFIXES)


def _deliver(msg: EmailMessage) -> None:
    if not deliverable(msg["To"]):
        OUTBOX.mkdir(parents=True, exist_ok=True)
        name = f"{datetime.now(timezone.utc):%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:6]}.eml"
        (OUTBOX / name).write_bytes(bytes(msg))
        log.info("Email to demo address %s not sent (no mailbox); saved to %s", msg["To"], OUTBOX / name)
        return
    if settings.brevo_api_key:
        _deliver_brevo(msg)
        return
    if not settings.email_enabled:
        OUTBOX.mkdir(parents=True, exist_ok=True)
        name = f"{datetime.now(timezone.utc):%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:6]}.eml"
        (OUTBOX / name).write_bytes(bytes(msg))
        log.warning("SMTP not configured: email to %s (%s) saved to %s", msg["To"], msg["Subject"], OUTBOX / name)
        return
    ctx = ssl.create_default_context()
    try:
        if settings.smtp_use_ssl or settings.smtp_port == 465:
            with smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, context=ctx, timeout=20) as s:
                s.login(settings.smtp_username.strip(), settings.smtp_password.replace(" ", "").strip())
                s.send_message(msg)
        else:
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as s:
                s.starttls(context=ctx)
                s.login(settings.smtp_username.strip(), settings.smtp_password.replace(" ", "").strip())
                s.send_message(msg)
        log.info("Email sent to %s: %s", msg["To"], msg["Subject"])
    except (smtplib.SMTPException, OSError) as e:
        log.error("Email to %s failed: %s", msg["To"], e)
        raise EmailError(str(e)) from e


def send(to: str, subject: str, title: str, paragraphs: list[str], button: tuple[str, str] | None = None,
         background: bool = True, attachments: list[tuple[str, bytes, str]] | None = None) -> None:
    """attachments: (filename, data, mime type such as "application/pdf")."""
    body = "".join(f'<p style="line-height:1.6;color:#334155">{html.escape(p)}</p>' for p in paragraphs)
    text = "\n\n".join([title, *paragraphs] + ([f"{button[0]}: {button[1]}"] if button else []))
    msg = _build(to, subject, text, _layout(title, body, button))
    for name, data, mime in attachments or []:
        maintype, subtype = mime.split("/", 1)
        msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=name)
    if background:
        threading.Thread(target=lambda: _safe(msg), daemon=True).start()
    else:
        _deliver(msg)


def _safe(msg: EmailMessage) -> None:
    try:
        _deliver(msg)
    except EmailError:
        pass


def status() -> dict:
    return {"enabled": settings.email_enabled, "host": "api.brevo.com (HTTPS)" if settings.brevo_api_key else settings.smtp_host or None,
            "from": settings.smtp_from or settings.smtp_username or None,
            "outbox": None if settings.email_enabled else str(OUTBOX)}
