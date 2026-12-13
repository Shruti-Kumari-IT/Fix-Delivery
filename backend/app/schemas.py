"""Request validation schemas (responses are produced by app/serializers.py)."""
from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

CATEGORIES = Literal["runtime", "api", "database", "crash", "performance", "dependency", "security"]
SEVERITIES = Literal["low", "medium", "high", "critical"]
TIERS = Literal["express", "standard", "planned"]


def _strong(pw: str) -> str:
    if len(pw) < 8 or not re.search(r"[A-Za-z]", pw) or not re.search(r"\d", pw):
        raise ValueError("Password must be at least 8 characters and contain letters and numbers")
    return pw


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(default="", max_length=120)
    company: str = Field(default="", max_length=120)

    @field_validator("password")
    @classmethod
    def _pw(cls, v: str) -> str:
        return _strong(v)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(max_length=128)


class ProfileIn(BaseModel):
    full_name: str = Field(default="", max_length=120)
    company: str = Field(default="", max_length=120)
    phone: str | None = Field(default=None, max_length=20)  # None = leave unchanged, "" = remove
    notify_sms: bool | None = None
    notify_whatsapp: bool | None = None
    callmebot_apikey: str | None = Field(default=None, max_length=40)  # free WhatsApp alerts; "" = remove


class PasswordChangeIn(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def _pw(cls, v: str) -> str:
        return _strong(v)


class ForgotIn(BaseModel):
    email: EmailStr


class ResetIn(BaseModel):
    token: str = ""
    email: str = ""
    code: str = ""
    new_password: str = Field(min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def _pw(cls, v: str) -> str:
        return _strong(v)


class ProjectIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=2000)
    language: Literal["python"] = "python"
    framework: Literal["fastapi", "flask", "django", "python", "unknown"] = "unknown"


class GithubImportIn(BaseModel):
    repo: str = Field(pattern=r"^[A-Za-z0-9_.\-]{1,100}/[A-Za-z0-9_.\-]{1,100}$")
    branch: str = Field(default="", max_length=200)


class NightlyIn(BaseModel):
    enabled: bool
    hour: int = Field(default=2, ge=0, le=23)


class RejectIn(BaseModel):
    feedback: str = Field(default="", max_length=4000)


class ApproveIn(BaseModel):
    comment: str = Field(default="", max_length=4000)


class GithubConnectIn(BaseModel):
    token: str = Field(min_length=20, max_length=300)


class AdminUserUpdate(BaseModel):
    role: Literal["customer", "admin"] | None = None
    is_active: bool | None = None
