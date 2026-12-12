"""Password hashing, JWT tokens, secret encryption and record signing."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
import jwt
from cryptography.fernet import Fernet, InvalidToken

from .config import get_settings

settings = get_settings()


def hash_password(password: str) -> str:
    # bcrypt only uses the first 72 bytes; pre-hash to support long passphrases safely.
    digest = base64.b64encode(hashlib.sha256(password.encode()).digest())
    return bcrypt.hashpw(digest, bcrypt.gensalt(rounds=12)).decode()


def verify_password(password: str, hashed: str) -> bool:
    digest = base64.b64encode(hashlib.sha256(password.encode()).digest())
    try:
        return bcrypt.checkpw(digest, hashed.encode())
    except ValueError:
        return False


def create_access_token(subject: str, role: str, expires_minutes: int | None = None) -> str:
    now = datetime.now(timezone.utc)
    exp = now + timedelta(minutes=expires_minutes or settings.access_token_expire_minutes)
    payload = {"sub": subject, "role": role, "iat": int(now.timestamp()), "exp": int(exp.timestamp()), "typ": "access"}
    return jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm)


def create_reset_token(email: str) -> str:
    now = datetime.now(timezone.utc)
    payload = {"sub": email, "typ": "reset", "exp": int((now + timedelta(minutes=30)).timestamp())}
    return jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm)


def new_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_code(code: str, purpose: str, email: str) -> str:
    return hmac.new(("code:" + settings.secret_key).encode(), f"{purpose}|{email.lower()}|{code.strip()}".encode(),
                    hashlib.sha256).hexdigest()


def create_verify_token(email: str) -> str:
    now = datetime.now(timezone.utc)
    payload = {"sub": email, "typ": "verify", "exp": int((now + timedelta(hours=48)).timestamp())}
    return jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm)


def decode_token(token: str, expected_type: str = "access") -> dict[str, Any] | None:
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError:
        return None
    if payload.get("typ") != expected_type:
        return None
    return payload


def _fernet() -> Fernet:
    key = base64.urlsafe_b64encode(hashlib.sha256(("fernet:" + settings.secret_key).encode()).digest())
    return Fernet(key)


def encrypt_secret(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt_secret(token: str) -> str | None:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken:
        return None


def sign_record(record: dict[str, Any]) -> str:
    """HMAC-SHA256 signature over a canonical JSON record (twin deletion, verification proof)."""
    body = json.dumps(record, sort_keys=True, default=str).encode()
    return hmac.new(("sign:" + settings.secret_key).encode(), body, hashlib.sha256).hexdigest()


def verify_record(record: dict[str, Any], signature: str) -> bool:
    return hmac.compare_digest(sign_record(record), signature)
