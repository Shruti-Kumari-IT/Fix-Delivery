"""Customer reviews of delivered fixes and live support chat (customer <-> admin)."""
from __future__ import annotations

import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..deps import get_current_user, require_admin
from ..models import RepairJob, Review, SupportMessage, User
from ..services import email as mailer
from ..services.billing import is_settled
from ..services.events import audit, notify

router = APIRouter(tags=["community"])
settings = get_settings()
REVIEWABLE = {"APPROVED", "PR_CREATED", "COMPLETED"}
_chat_hits: dict[int, deque] = defaultdict(deque)


def _iso(d: datetime | None) -> str | None:
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).isoformat() if d else None


def _public_name(u: User | None) -> str:
    if not u or not u.full_name.strip():
        return "Verified customer"
    parts = u.full_name.split()
    return parts[0] + (f" {parts[-1][0]}." if len(parts) > 1 else "")


def review_out(r: Review, admin: bool = False) -> dict:
    d = {"id": r.id, "job_id": r.job_id if admin else None, "rating": r.rating, "comment": r.comment,
         "name": r.display_name, "tier": r.tier, "created_at": _iso(r.created_at)}
    if admin:
        d["hidden"] = r.hidden
    return d


# ------------------------------------------------------------------ reviews
class ReviewIn(BaseModel):
    rating: int = Field(ge=1, le=5)
    comment: str = Field("", max_length=1000)
    show_name: bool = True


def _own_job(db: Session, job_id: str, user: User) -> RepairJob:
    job = db.get(RepairJob, job_id)
    if not job or job.owner_id != user.id:
        raise HTTPException(404, "Repair job not found")
    return job


@router.get("/api/jobs/{job_id}/review")
def get_review(job_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    job = _own_job(db, job_id, user)
    r = db.query(Review).filter(Review.job_id == job.id).first()
    eligible = job.status in REVIEWABLE and is_settled(db, job)
    return {"eligible": eligible, "review": review_out(r) if r else None}


@router.post("/api/jobs/{job_id}/review")
def put_review(job_id: str, body: ReviewIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    job = _own_job(db, job_id, user)
    if job.status not in REVIEWABLE or not is_settled(db, job):
        raise HTTPException(409, "You can rate a fix after it has been approved and paid")
    r = db.query(Review).filter(Review.job_id == job.id).first() or Review(job_id=job.id, owner_id=user.id)
    r.rating, r.comment = body.rating, body.comment.strip()
    r.display_name = _public_name(user) if body.show_name else "Verified customer"
    r.tier = job.issue.tier if job.issue else "patch"
    db.add(r)
    db.commit()
    audit(db, "review.saved", user.id, "job", job.id, {"rating": r.rating})
    return review_out(r)


@router.get("/api/reviews/public")
def public_reviews(db: Session = Depends(get_db)):
    q = db.query(Review).filter(Review.hidden.is_(False))
    count = q.count()
    avg = db.query(func.avg(Review.rating)).filter(Review.hidden.is_(False)).scalar()
    rows = q.order_by(Review.rating.desc(), Review.id.desc()).limit(9).all()
    return {"count": count, "average": round(float(avg), 2) if avg else None, "reviews": [review_out(r) for r in rows]}


@router.get("/api/admin/reviews")
def admin_reviews(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    return [review_out(r, admin=True) for r in db.query(Review).order_by(Review.id.desc()).limit(300).all()]


@router.post("/api/admin/reviews/{review_id}/toggle")
def admin_toggle_review(review_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    r = db.get(Review, review_id)
    if not r:
        raise HTTPException(404, "Review not found")
    r.hidden = not r.hidden
    db.commit()
    audit(db, "review.hidden" if r.hidden else "review.shown", admin.id, "review", r.id)
    return review_out(r, admin=True)


# ------------------------------------------------------------------ support chat
class ChatIn(BaseModel):
    body: str = Field(min_length=1, max_length=2000)


def msg_out(m: SupportMessage) -> dict:
    return {"id": m.id, "sender": m.sender, "body": m.body, "created_at": _iso(m.created_at)}


def _chat_rate_limit(uid: int) -> None:
    now, q = time.time(), _chat_hits[uid]
    while q and q[0] < now - 600:
        q.popleft()
    if len(q) >= 30:
        raise HTTPException(429, "You are sending messages too quickly. Please wait a few minutes.")
    q.append(now)


@router.get("/api/support/messages")
def my_messages(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.query(SupportMessage).filter(SupportMessage.thread_user_id == user.id).order_by(SupportMessage.id).all()
    changed = False
    for m in rows:
        if m.sender == "admin" and not m.read_by_customer:
            m.read_by_customer, changed = True, True
    if changed:
        db.commit()
    return {"messages": [msg_out(m) for m in rows[-200:]], "support": {"name": settings.support_name, "email": settings.support_email}}


@router.get("/api/support/unread")
def my_unread(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    n = db.query(SupportMessage).filter(SupportMessage.thread_user_id == user.id, SupportMessage.sender == "admin",
                                        SupportMessage.read_by_customer.is_(False)).count()
    return {"unread": n}


@router.post("/api/support/messages", status_code=201)
def send_message(body: ChatIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _chat_rate_limit(user.id)
    last = (db.query(SupportMessage).filter(SupportMessage.thread_user_id == user.id, SupportMessage.sender == "customer")
            .order_by(SupportMessage.id.desc()).first())
    m = SupportMessage(thread_user_id=user.id, sender="customer", body=body.body.strip(), read_by_customer=True)
    db.add(m)
    db.commit()
    from ..services.support_bot import reply_for

    answer, needs_human = reply_for(db, user, m.body)
    db.add(SupportMessage(thread_user_id=user.id, sender="bot", body=answer, read_by_customer=True, read_by_admin=True))
    db.commit()
    if not needs_human:
        return msg_out(m)
    last_at = last.created_at.replace(tzinfo=timezone.utc) if last and last.created_at.tzinfo is None else (last.created_at if last else None)
    if not last_at or datetime.now(timezone.utc) - last_at > timedelta(minutes=15):
        mailer.send(settings.support_email, f"[Fix Delivery] New support chat from {user.full_name or user.email}",
                    "New live chat message", [f"From: {user.full_name} <{user.email}>", m.body,
                                              "Reply from Admin > Support chat."],
                    button=("Open support chat", f"{settings.app_base_url.rstrip('/')}/app/admin"))
    return msg_out(m)


@router.get("/api/admin/support/threads")
def admin_threads(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    out = []
    for uid, last_id in db.query(SupportMessage.thread_user_id, func.max(SupportMessage.id)).group_by(SupportMessage.thread_user_id).all():
        last = db.get(SupportMessage, last_id)
        u = db.get(User, uid)
        unread = db.query(SupportMessage).filter(SupportMessage.thread_user_id == uid, SupportMessage.sender == "customer",
                                                 SupportMessage.read_by_admin.is_(False)).count()
        out.append({"user_id": uid, "email": u.email if u else "?", "name": u.full_name if u else "", "unread": unread,
                    "last": msg_out(last)})
    out.sort(key=lambda t: t["last"]["id"], reverse=True)
    return out


@router.get("/api/admin/support/threads/{user_id}")
def admin_thread(user_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.query(SupportMessage).filter(SupportMessage.thread_user_id == user_id).order_by(SupportMessage.id).all()
    for m in rows:
        if m.sender == "customer":
            m.read_by_admin = True
    db.commit()
    return [msg_out(m) for m in rows[-300:]]


@router.post("/api/admin/support/threads/{user_id}", status_code=201)
def admin_reply(user_id: int, body: ChatIn, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "Customer not found")
    m = SupportMessage(thread_user_id=user_id, sender="admin", body=body.body.strip(), read_by_admin=True)
    db.add(m)
    db.commit()
    notify(db, user_id, "Support replied", body.body.strip()[:160], kind="info", link="/app?chat=1")
    mailer.send(u.email, "[Fix Delivery] Support replied to your message", "You have a reply from support",
                [body.body.strip()], button=("Open chat", f"{settings.app_base_url.rstrip('/')}/app?chat=1"))
    return msg_out(m)
