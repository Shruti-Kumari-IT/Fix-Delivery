from __future__ import annotations

import re

import hmac
import logging
import time
from collections import defaultdict, deque
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..deps import get_current_user
from ..models import User
from ..schemas import ForgotIn, LoginIn, PasswordChangeIn, ProfileIn, RegisterIn, ResetIn
from datetime import timedelta

from ..security import (
    create_access_token, create_reset_token, create_verify_token, decode_token, hash_code, hash_password, new_code,
    verify_password,
)
from ..serializers import user_out
from ..services import email as mailer
from ..services.events import audit, notify

router = APIRouter(prefix="/api/auth", tags=["auth"])
log = logging.getLogger("fixdelivery.auth")
settings = get_settings()
_attempts: dict[str, deque] = defaultdict(deque)


def _rate_limit(key: str, limit: int = 10, window: int = 300) -> None:
    now = time.monotonic()
    q = _attempts[key]
    while q and now - q[0] > window:
        q.popleft()
    if len(q) >= limit:
        raise HTTPException(429, "Too many attempts. Please wait a few minutes and try again.")
    q.append(now)


def _ip(request: Request) -> str:
    return request.client.host if request.client else ""


def _base_url(request: Request) -> str:
    """Links in emails point at the UI the user is actually using (dev :5173 or the single-port app)."""
    origin = request.headers.get("origin", "")
    if origin and (origin in settings.cors_origin_list or origin.startswith(("http://localhost", "http://127.0.0.1"))):
        return origin.rstrip("/")
    return settings.app_base_url.rstrip("/")


def send_verification(user: User, base: str, db: Session | None = None, background: bool = True) -> None:
    code = new_code()
    if db is not None:
        user.verify_code_hash = hash_code(code, "verify", user.email)
        user.verify_code_expires_at = datetime.now(timezone.utc) + timedelta(hours=48)
        db.commit()
    link = f"{base}/verify-email?token={create_verify_token(user.email)}"
    mailer.send(user.email, f"{code} is your Fix Delivery confirmation code",
                f"Welcome to Fix Delivery{', ' + user.full_name if user.full_name else ''}!",
                [f"Your confirmation code is: {code}",
                 "Enter this code in the yellow banner at the top of your Fix Delivery dashboard (works from any device), "
                 "or click the button below on the computer where Fix Delivery is open.",
                 "The code and link are valid for 48 hours. If you did not create an account, you can ignore this email."],
                button=("Confirm my email", link), background=background)


def _aware(dt):
    return dt.replace(tzinfo=timezone.utc) if dt and dt.tzinfo is None else dt


def _mark_verified(db: Session, user: User, request: Request) -> None:
    if not user.email_verified:
        user.email_verified, user.email_verified_at = True, datetime.now(timezone.utc)
        user.verify_code_hash = user.verify_code_expires_at = None
        db.commit()
        audit(db, "auth.email_verified", user.id, "user", user.id, ip=_ip(request), security=True)
        notify(db, user.id, "Email confirmed", "Your account is fully activated.", kind="success")


@router.post("/register", status_code=201)
def register(body: RegisterIn, request: Request, db: Session = Depends(get_db)):
    _rate_limit("register:" + _ip(request), limit=20)
    email = body.email.lower()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(409, "An account with this email already exists")
    user = User(email=email, full_name=body.full_name.strip(), company=body.company.strip(),
                hashed_password=hash_password(body.password))
    db.add(user)
    db.commit()
    audit(db, "auth.register", user.id, "user", user.id, ip=_ip(request), security=True)
    send_verification(user, _base_url(request), db)
    notify(db, user.id, "Welcome to Fix Delivery", "Load the ShopKart demo project to see a full verified repair.",
           kind="success", link="/app/projects")
    return {"access_token": create_access_token(str(user.id), user.role), "token_type": "bearer", "user": user_out(user),
            "verification_email_sent": True, "email_delivery": "smtp" if settings.email_enabled else "outbox"}


@router.post("/verify-email")
def verify_email(body: dict, request: Request, db: Session = Depends(get_db)):
    payload = decode_token(str(body.get("token", "")), expected_type="verify")
    if not payload:
        raise HTTPException(400, "This confirmation link is invalid or has expired. Request a new one from the app.")
    user = db.query(User).filter(User.email == payload["sub"]).first()
    if not user:
        raise HTTPException(400, "Account not found")
    _mark_verified(db, user, request)
    return {"ok": True, "email": user.email}


@router.post("/verify-code")
def verify_code(body: dict, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _rate_limit("vcode:" + str(user.id), limit=8, window=900)
    if user.email_verified:
        return {"ok": True, "already_verified": True}
    code = "".join(ch for ch in str(body.get("code", "")) if ch.isdigit())
    exp = _aware(user.verify_code_expires_at)
    if len(code) != 6 or not user.verify_code_hash or not exp or exp < datetime.now(timezone.utc) \
            or not hmac.compare_digest(user.verify_code_hash, hash_code(code, "verify", user.email)):
        raise HTTPException(400, "That code is not correct or has expired. Check the latest email or resend a new code.")
    _mark_verified(db, user, request)
    return {"ok": True, "email": user.email}


@router.post("/resend-verification")
def resend_verification(request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _rate_limit("verify:" + str(user.id), limit=5, window=900)
    if user.email_verified:
        return {"ok": True, "already_verified": True}
    send_verification(user, _base_url(request), db)
    return {"ok": True, "email_delivery": "smtp" if settings.email_enabled else "outbox"}


@router.post("/login")
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    _rate_limit("login:" + _ip(request) + body.email.lower())
    user = db.query(User).filter(User.email == body.email.lower()).first()
    if not user or not verify_password(body.password, user.hashed_password):
        audit(db, "auth.login_failed", user.id if user else None, "user", body.email.lower(), ip=_ip(request), security=True)
        raise HTTPException(401, "Incorrect email or password")
    if not user.is_active:
        raise HTTPException(403, "This account has been disabled")
    user.last_login_at = datetime.now(timezone.utc)
    db.commit()
    audit(db, "auth.login", user.id, "user", user.id, ip=_ip(request), security=True)
    return {"access_token": create_access_token(str(user.id), user.role), "token_type": "bearer", "user": user_out(user)}


@router.post("/logout")
def logout(request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    audit(db, "auth.logout", user.id, "user", user.id, ip=_ip(request))
    return {"ok": True}


@router.get("/me")
def me(user: User = Depends(get_current_user)):
    return user_out(user)


@router.patch("/me")
def update_me(body: ProfileIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from ..services.messaging import PhoneError, normalize_phone

    user.full_name, user.company = body.full_name.strip(), body.company.strip()
    if body.phone is not None:
        try:
            user.phone = normalize_phone(body.phone) if body.phone.strip() else None
        except PhoneError as e:
            raise HTTPException(422, str(e))
    if body.notify_sms is not None:
        user.notify_sms = body.notify_sms
    if body.notify_whatsapp is not None:
        user.notify_whatsapp = body.notify_whatsapp
    if body.callmebot_apikey is not None:
        key = body.callmebot_apikey.strip()
        if key and not re.fullmatch(r"[A-Za-z0-9_-]{3,40}", key):
            raise HTTPException(422, "The CallMeBot API key should be the short code the bot sent you")
        user.callmebot_apikey = key or None
    if (user.notify_sms or user.notify_whatsapp) and not user.phone:
        raise HTTPException(422, "Add your mobile number to turn on SMS or WhatsApp alerts")
    db.commit()
    return user_out(user)


@router.post("/test-message")
def test_message(request: Request, user: User = Depends(get_current_user)):
    """Send a test SMS / WhatsApp to the user's saved number on the channels they turned on."""
    from ..services.messaging import send

    _rate_limit("testmsg:" + str(user.id), limit=5, window=600)
    if not user.phone:
        raise HTTPException(400, "Save your mobile number first")
    channels = [c for c, on in (("sms", user.notify_sms), ("whatsapp", user.notify_whatsapp)) if on]
    if not channels:
        raise HTTPException(400, "Turn on SMS or WhatsApp alerts first")
    out = {}
    for c in channels:
        try:
            out[c] = send(c, user.phone, "Fix Delivery: test alert. You will get messages like this when your fix is ready.",
                          user.callmebot_apikey)
        except RuntimeError as e:
            out[c] = f"failed: {e}"
    return out


@router.post("/change-password")
def change_password(body: PasswordChangeIn, request: Request, user: User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    if not verify_password(body.current_password, user.hashed_password):
        raise HTTPException(400, "Current password is incorrect")
    user.hashed_password = hash_password(body.new_password)
    db.commit()
    audit(db, "auth.password_changed", user.id, "user", user.id, ip=_ip(request), security=True)
    return {"ok": True}


@router.post("/forgot-password")
def forgot_password(body: ForgotIn, request: Request, db: Session = Depends(get_db)):
    _rate_limit("forgot:" + _ip(request), limit=5)
    user = db.query(User).filter(User.email == body.email.lower()).first()
    response = {"message": "If an account exists for that email, a reset link has been sent."}
    if user:
        token = create_reset_token(user.email)
        code = new_code()
        user.reset_code_hash = hash_code(code, "reset", user.email)
        user.reset_code_expires_at = datetime.now(timezone.utc) + timedelta(minutes=30)
        db.commit()
        audit(db, "auth.password_reset_requested", user.id, "user", user.id, ip=_ip(request), security=True)
        link = f"{_base_url(request)}/reset-password?token={token}"
        mailer.send(user.email, f"{code} is your Fix Delivery password reset code", "Password reset requested",
                    [f"Your password reset code is: {code}",
                     "Enter it on the Fix Delivery 'Forgot password' screen together with your new password, "
                     "or click the button below on the computer where Fix Delivery is open.",
                     "The code and link are valid for 30 minutes. If you did not request this, ignore this email: your password stays unchanged."],
                    button=("Choose a new password", link))
        if not settings.email_enabled and settings.environment == "development":
            response["dev_reset_token"] = token  # only when no SMTP is configured, for local development
    return response


@router.post("/reset-password")
def reset_password(body: ResetIn, request: Request, db: Session = Depends(get_db)):
    user = None
    if body.token:
        payload = decode_token(body.token, expected_type="reset")
        user = db.query(User).filter(User.email == payload["sub"]).first() if payload else None
    elif body.email and body.code:
        _rate_limit("rcode:" + body.email.lower() + _ip(request), limit=8, window=900)
        cand = db.query(User).filter(User.email == body.email.lower()).first()
        code = "".join(ch for ch in body.code if ch.isdigit())
        exp = _aware(cand.reset_code_expires_at) if cand else None
        if cand and cand.reset_code_hash and exp and exp > datetime.now(timezone.utc) and len(code) == 6 \
                and hmac.compare_digest(cand.reset_code_hash, hash_code(code, "reset", cand.email)):
            user = cand
    if not user:
        raise HTTPException(400, "The reset code or link is not correct or has expired. Request a new one.")
    user.hashed_password = hash_password(body.new_password)
    user.reset_code_hash = user.reset_code_expires_at = None
    if not user.email_verified:  # proving access to the mailbox also confirms the email
        user.email_verified, user.email_verified_at = True, datetime.now(timezone.utc)
    db.commit()
    audit(db, "auth.password_reset", user.id, "user", user.id, ip=_ip(request), security=True)
    return {"ok": True}


# ------------------------------------------------------------------ Google sign-in
class GoogleIn(BaseModel):
    credential: str = Field(min_length=20, max_length=5000)


def verify_google_credential(credential: str) -> dict:
    """Validate a Google Identity Services ID token with Google's tokeninfo endpoint."""
    import httpx

    if not settings.google_client_id:
        raise HTTPException(400, "Google sign-in is not configured on this server")
    try:
        r = httpx.get("https://oauth2.googleapis.com/tokeninfo", params={"id_token": credential}, timeout=10)
    except httpx.HTTPError:
        raise HTTPException(502, "Could not reach Google to verify the sign-in. Try again.")
    if r.status_code != 200:
        raise HTTPException(401, "Google sign-in could not be verified")
    info = r.json()
    if info.get("aud") != settings.google_client_id or info.get("iss") not in ("accounts.google.com", "https://accounts.google.com"):
        raise HTTPException(401, "This Google sign-in was not issued for Fix Delivery")
    if int(info.get("exp", 0)) < time.time():
        raise HTTPException(401, "Google sign-in expired. Please try again.")
    if str(info.get("email_verified")).lower() != "true" or not info.get("email"):
        raise HTTPException(401, "Your Google email address is not verified")
    return info


@router.post("/google")
def google_login(body: GoogleIn, request: Request, db: Session = Depends(get_db)):
    import secrets

    _rate_limit("google:" + _ip(request), limit=20)
    info = verify_google_credential(body.credential)
    email = info["email"].lower()
    user = db.query(User).filter(User.email == email).first()
    created = False
    if not user:
        user = User(email=email, full_name=info.get("name", "")[:255], hashed_password=hash_password(secrets.token_urlsafe(32)),
                    email_verified=True, email_verified_at=datetime.now(timezone.utc))
        db.add(user)
        created = True
    elif not user.is_active:
        raise HTTPException(403, "This account has been disabled")
    if not user.email_verified:  # Google has proven ownership of this address
        user.email_verified, user.email_verified_at = True, datetime.now(timezone.utc)
    user.last_login_at = datetime.now(timezone.utc)
    db.commit()
    audit(db, "auth.google_signup" if created else "auth.google_login", user.id, "user", user.id, ip=_ip(request), security=True)
    if created:
        notify(db, user.id, "Welcome to Fix Delivery", "Your account was created with Google. Report your first issue to get started.",
               kind="success", link="/app/issues/new")
    return {"access_token": create_access_token(str(user.id), user.role), "token_type": "bearer", "user": user_out(user),
            "created": created}
