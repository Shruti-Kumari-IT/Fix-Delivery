"""Application configuration loaded from environment variables / .env."""
from __future__ import annotations

import os
import secrets
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # FD_IGNORE_DOTENV=1 (used by the test suite) keeps real credentials in .env out of tests.
        env_file=None if os.environ.get("FD_IGNORE_DOTENV") else (str(BACKEND_DIR.parent / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
        env_ignore_empty=True,  # `DATABASE_URL=` in .env means "use the default", not an empty URL
    )

    app_name: str = "Fix Delivery"
    environment: str = "development"

    # Security
    secret_key: str = ""
    access_token_expire_minutes: int = 60 * 12
    jwt_algorithm: str = "HS256"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Database: SQLite fallback for local development, PostgreSQL in production
    database_url: str = f"sqlite:///{(BACKEND_DIR / 'data' / 'fixdelivery.db').as_posix()}"

    # Storage
    storage_dir: str = str(BACKEND_DIR / "data" / "storage")
    max_upload_mb: int = 25
    max_archive_uncompressed_mb: int = 100
    max_archive_files: int = 5000

    # AI
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-sonnet-5-5"
    ai_provider: str = "auto"  # auto | llm | mock
    ai_max_tokens: int = 8000
    # If the cloud AI cannot be used (no credit, bad key, outage), continue the repair with the built-in engine.
    ai_fallback: bool = True

    # Background processing
    task_backend: str = "thread"  # thread | celery
    redis_url: str = "redis://localhost:6379/0"
    worker_threads: int = 2

    # Error Twin sandbox
    twin_runner: str = "auto"  # auto | docker | local
    twin_image: str = "fixdelivery-twin:latest"
    twin_cpu_limit: str = "1.0"
    search_workers: int = 2  # candidate fixes tested in parallel inside one twin (each gets its own project copy)
    twin_memory_limit: str = "512m"
    twin_pids_limit: int = 256
    twin_timeout_seconds: int = 180
    retention_grace_minutes: int = 10  # "delete after delivery" waits this long so a download can finish
    twin_ttl_minutes: int = 60
    # Local sandbox only ever runs built-in demo projects unless this is explicitly enabled.
    allow_local_sandbox_for_uploads: bool = False

    # Fix safeguards (from the business plan)
    max_fix_files: int = 3
    max_fix_changed_lines: int = 60

    # Payments (Razorpay: UPI, cards, netbanking, wallets). Without keys the platform runs in clearly
    # labelled TEST payment mode where no money is moved.
    razorpay_key_id: str = ""
    razorpay_key_secret: str = ""
    payment_currency: str = "INR"
    price_express: int = 10000
    price_standard: int = 6000
    price_planned: int = 2000

    # Email (SMTP). Gmail: SMTP_HOST=smtp.gmail.com, SMTP_PORT=587, SMTP_USERNAME=<you>@gmail.com,
    # SMTP_PASSWORD=<16-character Google App Password>. Without SMTP settings emails are written to
    # backend/data/outbox/ and the server log instead of being sent.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_use_ssl: bool = False  # True for port 465
    app_base_url: str = "http://localhost:8000"
    require_email_verification: bool = True  # unverified users can sign in but cannot submit repairs

    @property
    def email_enabled(self) -> bool:
        return bool(self.brevo_api_key or (self.smtp_host and self.smtp_username and self.smtp_password))

    # Brevo (brevo.com) HTTPS email API: use it where SMTP ports are blocked (e.g. Render's free plan).
    # The sender (SMTP_FROM, or SUPPORT_EMAIL) must be a verified sender in your Brevo account.
    brevo_api_key: str = ""

    # Subscriptions (monthly, per service) and UPI QR payments
    price_sub_fix_patch: int = 20000
    price_sub_patch_guard: int = 12000
    upi_id: str = ""  # e.g. yourname@okaxis (shown under the QR code)
    upi_payee_name: str = "Fix Delivery"

    # Support contact shown in the UI
    support_name: str = "Shruti Kumari"
    support_email: str = "shrutipanjiyar8@gmail.com"
    support_whatsapp: str = ""  # e.g. 919876543210 (country code + number) shows a WhatsApp chat button

    # Tax invoices (GST). Listed prices are GST-inclusive; the PDF shows the taxable value and CGST/SGST split.
    gst_rate: int = 18
    gstin: str = ""  # your GSTIN, printed on tax invoices when set
    business_name: str = "Fix Delivery"
    business_address: str = ""

    # SMS + WhatsApp alerts through Twilio (twilio.com). Without these, messages are saved to data/outbox/messages.log.
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_sms_from: str = ""  # your Twilio phone number, e.g. +15551234567
    twilio_whatsapp_from: str = "+14155238886"  # Twilio WhatsApp sandbox number (or your approved sender)

    # Google sign-in (Google Identity Services). Create an OAuth "Web application" client id in Google Cloud.
    google_client_id: str = ""

    @property
    def payment_mode(self) -> str:
        return "razorpay" if self.razorpay_key_id and self.razorpay_key_secret else "test"

    # GitHub
    github_token: str = ""  # optional server-wide fallback; users connect their own tokens
    github_api_url: str = "https://api.github.com"

    # Nightly patch scheduler
    scheduler_enabled: bool = True
    scheduler_poll_seconds: int = 60

    # Demo seeding
    seed_demo_data: bool = True
    demo_user_email: str = "demo@fixdelivery.dev"
    demo_user_password: str = "DemoPass123!"
    admin_email: str = "admin@fixdelivery.dev"
    admin_password: str = "AdminPass123!"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def effective_ai_provider(self) -> str:
        if self.ai_provider in ("mock", "builtin", "free"):
            return "mock"  # built-in engine: fix patterns + verified search, no AI service, no cost
        if self.ai_provider in ("llm", "cloud"):
            return "llm"
        return "llm" if self.anthropic_api_key else "mock"


def _ensure_secret(settings: Settings) -> Settings:
    if not settings.secret_key:
        # Persist a generated key locally so tokens survive restarts in development.
        key_file = BACKEND_DIR / "data" / ".secret_key"
        key_file.parent.mkdir(parents=True, exist_ok=True)
        if key_file.exists():
            settings.secret_key = key_file.read_text().strip()
        else:
            settings.secret_key = secrets.token_urlsafe(48)
            key_file.write_text(settings.secret_key)
    return settings


@lru_cache
def get_settings() -> Settings:
    s = _ensure_secret(Settings())
    # Hosted Postgres providers (Neon, Render, Supabase) give "postgres://" or "postgresql://" URLs;
    # SQLAlchemy needs the driver name for psycopg 3.
    for prefix in ("postgres://", "postgresql://"):
        if s.database_url.startswith(prefix):
            s.database_url = "postgresql+psycopg://" + s.database_url[len(prefix):]
    Path(s.storage_dir).mkdir(parents=True, exist_ok=True)
    return s
