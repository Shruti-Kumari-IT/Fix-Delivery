"""Notifications, GitHub connection and system info endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..deps import get_current_user
from ..models import GitHubConnection, Notification, User
from ..schemas import GithubConnectIn
from ..security import decrypt_secret, encrypt_secret
from ..serializers import iso, notification_out
from ..services.events import audit
from ..services.messaging import configured as messaging_status
from ..services.github.client import GitHubClient, GitHubError
from ..services.twin.runners import runner_status

router = APIRouter(prefix="/api", tags=["misc"])
settings = get_settings()


@router.get("/health")
def health():
    return {"status": "ok", "app": settings.app_name}


@router.get("/system/info")
def system_info():
    rs = runner_status()
    return {
        "ai_provider": settings.effective_ai_provider,
        "ai_model": settings.anthropic_model if settings.effective_ai_provider == "llm" else "fixdelivery-rules-v1",
        "demo_mode": settings.effective_ai_provider == "mock",
        "twin_runner": rs,
        "task_backend": settings.task_backend,
        "payment_mode": settings.payment_mode,
        "email": {"enabled": settings.email_enabled, "require_verification": settings.require_email_verification},
        "support": {"name": settings.support_name, "email": settings.support_email,
                    "whatsapp": "".join(ch for ch in settings.support_whatsapp if ch.isdigit()) or None},
        "google_client_id": settings.google_client_id or None,
        "messaging": messaging_status(),
        "github_api": settings.github_api_url,
        "limits": {"max_fix_files": settings.max_fix_files, "max_fix_changed_lines": settings.max_fix_changed_lines,
                   "twin_timeout_seconds": settings.twin_timeout_seconds, "max_upload_mb": settings.max_upload_mb},
    }


@router.get("/notifications")
def notifications(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    items = db.query(Notification).filter(Notification.user_id == user.id).order_by(Notification.id.desc()).limit(50).all()
    unread = db.query(Notification).filter(Notification.user_id == user.id, Notification.read.is_(False)).count()
    return {"unread": unread, "items": [notification_out(n) for n in items]}


@router.post("/notifications/{nid}/read")
def mark_read(nid: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    n = db.get(Notification, nid)
    if not n or n.user_id != user.id:
        raise HTTPException(404, "Not found")
    n.read = True
    db.commit()
    return {"ok": True}


@router.post("/notifications/read-all")
def mark_all(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.query(Notification).filter(Notification.user_id == user.id, Notification.read.is_(False)).update({"read": True})
    db.commit()
    return {"ok": True}


@router.get("/github/status")
def github_status(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    c = db.query(GitHubConnection).filter(GitHubConnection.user_id == user.id).first()
    return {"connected": bool(c), "username": c.username if c else None, "scopes": c.scopes if c else None,
            "connected_at": iso(c.created_at) if c else None}


@router.post("/github/connect")
def github_connect(body: GithubConnectIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        info = GitHubClient(body.token.strip()).user()
    except GitHubError as e:
        raise HTTPException(400, f"Token could not be verified with GitHub: {e}")
    c = db.query(GitHubConnection).filter(GitHubConnection.user_id == user.id).first()
    if not c:
        c = GitHubConnection(user_id=user.id, username=info["login"], encrypted_token="")
        db.add(c)
    c.username, c.scopes, c.encrypted_token = info["login"], info["scopes"], encrypt_secret(body.token.strip())
    db.commit()
    audit(db, "github.connected", user.id, "github", info["login"], security=True)
    return {"connected": True, "username": c.username, "scopes": c.scopes}


@router.delete("/github/connect")
def github_disconnect(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.query(GitHubConnection).filter(GitHubConnection.user_id == user.id).delete()
    db.commit()
    audit(db, "github.disconnected", user.id, "github", "", security=True)
    return {"connected": False}


@router.get("/github/repos")
def github_repos(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    c = db.query(GitHubConnection).filter(GitHubConnection.user_id == user.id).first()
    token = decrypt_secret(c.encrypted_token) if c else None
    if not token:
        raise HTTPException(400, "GitHub is not connected")
    try:
        return GitHubClient(token).repos()
    except GitHubError as e:
        raise HTTPException(502, str(e))
