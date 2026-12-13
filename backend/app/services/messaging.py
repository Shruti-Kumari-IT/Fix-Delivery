"""SMS and WhatsApp alerts.

* WhatsApp, free: CallMeBot (callmebot.com). Each user activates it once from their own WhatsApp and saves
  the API key they receive in Settings. Free for personal use.
* SMS and WhatsApp, paid: Twilio's REST API (server-wide credentials in .env).

Customers opt in on the Settings page (phone number + SMS and/or WhatsApp). Alerts go out when a fix is
ready for approval, needs human review, failed, or when a security patch is ready.
Without Twilio credentials the messages are written to data/outbox/messages.log so nothing is lost.
"""
from __future__ import annotations

import logging
import re
import threading
from datetime import datetime, timezone
from pathlib import Path

import httpx

from ..config import get_settings

settings = get_settings()
log = logging.getLogger("fixdelivery.messaging")
LOG_FILE = Path(settings.storage_dir).parent / "outbox" / "messages.log"


class PhoneError(ValueError):
    pass


def normalize_phone(raw: str) -> str:
    """Return +<country><number>. A bare 10-digit number is treated as Indian (+91)."""
    s = re.sub(r"[\s\-().]", "", raw or "")
    if s.startswith("00"):
        s = "+" + s[2:]
    if re.fullmatch(r"[6-9]\d{9}", s):
        s = "+91" + s
    elif re.fullmatch(r"0[6-9]\d{9}", s):
        s = "+91" + s[1:]
    elif re.fullmatch(r"91[6-9]\d{9}", s):
        s = "+" + s
    if not re.fullmatch(r"\+[1-9]\d{7,14}", s):
        raise PhoneError("Enter a valid mobile number, e.g. 9876543210 or +919876543210")
    return s


def configured() -> dict:
    ok = bool(settings.twilio_account_sid and settings.twilio_auth_token)
    return {"sms": ok and bool(settings.twilio_sms_from), "whatsapp": ok and bool(settings.twilio_whatsapp_from),
            "whatsapp_free": True}


def _send_callmebot(to: str, body: str, apikey: str) -> str:
    try:
        r = httpx.get("https://api.callmebot.com/whatsapp.php",
                      params={"phone": to, "text": body[:1000], "apikey": apikey}, timeout=25)
    except httpx.HTTPError as e:
        raise RuntimeError(f"Could not reach CallMeBot: {e}") from e
    text = re.sub(r"<[^>]+>", " ", r.text)
    if r.status_code >= 400 or re.search(r"apikey is invalid|not valid|error", text, re.I):
        raise RuntimeError("CallMeBot did not accept the message: " + " ".join(text.split())[:200])
    log.info("whatsapp (CallMeBot) sent to %s", to)
    return "sent"


def _save(channel: str, to: str, body: str) -> str:
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(f"{datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S} [{channel}] to {to}: {body}\n")
    log.warning("Twilio not configured: %s to %s saved to %s", channel, to, LOG_FILE)
    return "saved"


def send(channel: str, to: str, body: str, callmebot_apikey: str | None = None) -> str:
    """Send one message now. Returns "sent", "saved" (not configured) or raises RuntimeError."""
    if channel == "whatsapp" and callmebot_apikey and not configured()["whatsapp"]:
        return _send_callmebot(to, body, callmebot_apikey)
    if not configured()[channel]:
        return _save(channel, to, body)
    sender = settings.twilio_sms_from if channel == "sms" else "whatsapp:" + settings.twilio_whatsapp_from.removeprefix("whatsapp:")
    dest = to if channel == "sms" else "whatsapp:" + to
    try:
        r = httpx.post(f"https://api.twilio.com/2010-04-01/Accounts/{settings.twilio_account_sid}/Messages.json",
                       data={"From": sender, "To": dest, "Body": body[:1500]},
                       auth=(settings.twilio_account_sid, settings.twilio_auth_token), timeout=20)
    except httpx.HTTPError as e:
        raise RuntimeError(f"Could not reach Twilio: {e}") from e
    if r.status_code >= 400:
        try:
            msg = r.json().get("message", r.text[:200])
        except ValueError:
            msg = r.text[:200]
        raise RuntimeError(f"Twilio error {r.status_code}: {msg}")
    log.info("%s sent to %s", channel, to)
    return "sent"


def alert_user(user, text: str) -> None:
    """Fire-and-forget alert on every channel the user opted into."""
    if not user or not user.is_active or not user.phone:
        return
    channels = [c for c, on in (("sms", user.notify_sms), ("whatsapp", user.notify_whatsapp)) if on]
    if not channels:
        return
    phone = user.phone
    key = getattr(user, "callmebot_apikey", None)

    def run() -> None:
        for c in channels:
            try:
                send(c, phone, text, key)
            except Exception as e:  # never break the repair pipeline because of an SMS
                log.error("%s alert to %s failed: %s", c, phone, e)

    threading.Thread(target=run, daemon=True).start()
