"""Fix Delivery API application."""
from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .api import admin, auth, billing, community, dashboard, issues, jobs, misc, projects, security_api, subscriptions
from .config import BACKEND_DIR, get_settings
from .database import SessionLocal

settings = get_settings()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("fixdelivery")


def run_migrations() -> None:
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.attributes["skip_logging"] = True
    cfg.set_main_option("sqlalchemy.url", settings.database_url.replace("%", "%%"))
    command.upgrade(cfg, "head")


def seed() -> None:
    from .models import Role, User
    from .security import hash_password

    db = SessionLocal()
    try:
        # The shared public demo login is switched off: only people who sign up (or sign in) can enter.
        demo = db.query(User).filter(User.email == settings.demo_user_email).first()
        if demo and demo.is_active and demo.role != Role.admin.value:
            demo.is_active = False
        # On a public website the admin password must not be the public default from the code.
        public_site = settings.app_base_url.startswith("https://") and "localhost" not in settings.app_base_url
        weak = settings.admin_password in ("AdminPass123!", "admin", "password", "") or len(settings.admin_password) < 12
        if public_site and weak:
            log.error("ADMIN_PASSWORD is the public default or shorter than 12 characters. The admin account is "
                      "disabled until a strong ADMIN_PASSWORD is set in the hosting settings.")
            admin = db.query(User).filter(User.email == settings.admin_email).first()
            if admin:
                admin.is_active = False
        for email, pw, role, name in (
            () if (public_site and weak) else
            ((settings.admin_email, settings.admin_password, Role.admin.value, "Platform Admin"),)
        ):
            existing = db.query(User).filter(User.email == email).first()
            if existing and public_site:
                from .security import verify_password

                # the hosting settings are the source of truth for the admin password on a public site
                existing.is_active = True
                if not verify_password(pw, existing.hashed_password):
                    existing.hashed_password = hash_password(pw)
            if existing and not existing.email_verified:
                existing.email_verified = True  # seeded demo accounts never need confirmation
            if not existing:
                db.add(User(email=email, hashed_password=hash_password(pw), role=role, full_name=name,
                            company="Fix Delivery Demo", email_verified=True))
        db.commit()
        from .services.coupons import seed_default

        seed_default(db)
    finally:
        db.close()


def import_payment_qr() -> None:
    """Pick up a UPI QR image dropped in the project folder as payment-qr.png / .jpg / .jpeg / .webp."""
    import shutil

    from .api.subscriptions import QR_DIR

    if os.environ.get("FD_IGNORE_DOTENV"):
        return
    for name in ("payment-qr.png", "payment-qr.jpg", "payment-qr.jpeg", "payment-qr.webp"):
        src = BACKEND_DIR.parent / name
        if src.exists():
            QR_DIR.mkdir(parents=True, exist_ok=True)
            for old in QR_DIR.glob("upi-qr.*"):
                old.unlink()
            ext = ".jpg" if name.endswith(("jpg", "jpeg")) else Path(name).suffix
            shutil.copyfile(src, QR_DIR / f"upi-qr{ext}")
            log.info("Payment QR code imported from %s", src)
            return


def recover_interrupted_jobs() -> None:
    """Jobs that were mid-pipeline when the server stopped are marked FAILED honestly (never 'fixed')."""
    from .models import ACTIVE_STATUSES, JobEvent, RepairJob

    db = SessionLocal()
    try:
        stuck = db.query(RepairJob).filter(RepairJob.status.in_([s.value for s in ACTIVE_STATUSES])).all()
        for j in stuck:
            j.status, j.progress = "FAILED", 100
            j.error_message = "Interrupted by a server restart before completion. Use Retry to run it again."
            j.finished_at = datetime.now(timezone.utc)
            db.add(JobEvent(job_id=j.id, status="FAILED", stage="FAILED", level="error", message=j.error_message))
        db.commit()
        if stuck:
            log.warning("Marked %d interrupted job(s) as FAILED", len(stuck))
    finally:
        db.close()


def _seal_legacy() -> None:
    from .services.vault import seal_legacy_sources

    db = SessionLocal()
    try:
        r = seal_legacy_sources(db, shred_work=settings.task_backend == "thread")
        if r["sealed"] or r["failed"] or r["work_folders_shredded"]:
            log.info("Vault start-up check: %s", r)
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.environment == "production":
        # A public site must never run with the admin password published in the README.
        if settings.seed_demo_data and settings.admin_password in ("AdminPass123!", "") :
            raise RuntimeError("ENVIRONMENT=production: set your own ADMIN_PASSWORD (and ADMIN_EMAIL) before going online.")
        if not os.environ.get("SECRET_KEY"):
            raise RuntimeError("ENVIRONMENT=production: set SECRET_KEY so sign-ins survive restarts.")
    run_migrations()
    if settings.seed_demo_data:
        seed()
    import_payment_qr()
    _seal_legacy()
    if settings.task_backend == "thread":
        recover_interrupted_jobs()
    from .workers.scheduler import start_background_scheduler, stop_background_scheduler, tick

    tick()  # reap expired twins at startup
    start_background_scheduler()
    log.info("Fix Delivery ready (AI provider: %s, task backend: %s)", settings.effective_ai_provider, settings.task_backend)
    yield
    stop_background_scheduler()
    from .workers.queue import shutdown

    shutdown()


app = FastAPI(title="Fix Delivery API", version="1.0.0", lifespan=lifespan,
              description="AI-powered managed software repair with isolated Error Twins and verified fixes.")
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origin_list, allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    return response


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    log.exception("Unhandled error on %s", request.url.path)
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


for r in (auth.router, projects.router, issues.router, jobs.router, dashboard.router, security_api.router,
          misc.router, admin.router, billing.router, subscriptions.router, community.router):
    app.include_router(r)

# Serve the built frontend (npm run build) from the same origin when it exists.
DIST = BACKEND_DIR.parent / "frontend" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        if full_path.startswith("api/"):
            return JSONResponse(status_code=404, content={"detail": "Not found"})
        candidate = (DIST / full_path).resolve()
        if full_path and candidate.is_file() and DIST.resolve() in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(DIST / "index.html")
