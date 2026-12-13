"""Instant answers in the support chat (built-in, free, no AI service).

Every customer message gets an immediate reply: a matching help answer, plus live facts from the customer's
own account (their latest repair jobs and bug scans) where the question is about them. Questions it cannot
answer are passed to the team, and the reply says so. A person from the team can still reply in the same chat.
"""
from __future__ import annotations

import re

from sqlalchemy.orm import Session

from ..models import BugScan, Project, RepairJob, User

HUMAN = "A team member has also been notified and will reply here."

INTENTS: list[tuple[str, list[str], str]] = [
    ("find_bug", ["find bug", "find error", "find the bug", "find errors", "scan", "detect", "bug in my", "error in my",
                  "errors in my", "check my project", "no error", "not finding", "shows no", "showing no"],
     "To find bugs automatically: open Projects → your project → press **Find bugs**. The Bug scan reads every file "
     "for known bug patterns and security problems, runs your tests, and calls every API route inside a sealed Error "
     "Twin (1–3 minutes). Findings marked *auto-fixable* have a **Fix automatically** button.\n\nNote: *Security "
     "scan* and *patch check* only look for vulnerable packages, so they can say \"no issues\" even when the code has bugs."),
    ("fix_bug", ["fix", "repair", "solve", "correct my", "resolve"],
     "To get a bug fixed: Report issue → choose the project → describe the problem and paste the error. Best results: "
     "add a short *failing test* in the \"Failing test\" box (there is a template). The engine reproduces the bug, "
     "locates it, tests candidate fixes in an Error Twin and only delivers a fix that passes your tests. You approve it "
     "before anything changes."),
    ("upload", ["upload", "zip", "github", "import", "add project", "new project"],
     "Projects → New project → upload a .zip of your code (or import from GitHub). Your code is encrypted at rest and "
     "can be deleted automatically after delivery (project page → Data retention)."),
    ("status", ["status", "where is my", "progress", "how long", "my job", "my repair", "update on"], ""),
    ("payment", ["pay", "payment", "upi", "razorpay", "invoice", "refund", "price", "pricing", "cost", "plan", "charge",
                 "subscription", "gst"],
     "Plans and payments are on the Billing page. Invoices (with GST) can be downloaded there. For a refund or a "
     "payment problem, share the invoice number here and the team will check it."),
    ("login", ["login", "log in", "sign in", "google", "password", "otp", "verify email", "account"],
     "Sign-in help: use *Forgot password* on the sign-in page to reset it. If **Sign in with Google** shows "
     "\"Access blocked: no registered origin\", the site owner must add this website's address to the Google OAuth "
     "client (Google Cloud Console → Credentials → Authorised JavaScript origins). Email + password sign-in always works."),
    ("alerts", ["whatsapp", "sms", "alert", "notification", "message me"],
     "Alerts: Settings → SMS & WhatsApp alerts. Free WhatsApp alerts work through CallMeBot: save +34 644 66 32 62 in "
     "your contacts, send it \"I allow callmebot to send me messages\" on WhatsApp, paste the API key it replies with "
     "into Settings and press Send test message. SMS needs a paid SMS provider on the server."),
    ("delete", ["delete", "privacy", "data", "retention", "certificate", "confidential"],
     "Your code is encrypted with its own key. On the project page → Data retention you can delete it now or "
     "automatically after delivery; you get a signed deletion certificate (PDF)."),
    ("human", ["human", "agent", "person", "talk to", "call me", "contact"], ""),
    ("hello", ["hello", "hi", "hey", "namaste", "good morning", "good evening"],
     "Hi! I can help with finding and fixing bugs, uploads, payments, sign-in and alerts. What do you need?"),
    ("thanks", ["thank", "thanks", "thx", "ok", "okay", "great", "nice", "bye", "got it", "done", "perfect",
                "dhanyavad", "shukriya"],
     "You're welcome! Ask here any time if you need help with a scan, a fix or your account."),
]


def _match(text: str) -> str | None:
    t = " " + re.sub(r"\s+", " ", text.lower()) + " "
    for key, words, _ in INTENTS:
        if any((" " + w + " ") in t or (len(w) > 4 and w in t) for w in words):
            return key
    return None


def _status(db: Session, user: User) -> str:
    jobs = (db.query(RepairJob).filter(RepairJob.owner_id == user.id).order_by(RepairJob.created_at.desc()).limit(3).all())
    lines = []
    for j in jobs:
        title = j.issue.title if j.issue else "security patch check"
        status = str(getattr(j.status, "value", j.status)).replace("_", " ").lower()
        lines.append(f"• {j.id} — {title[:60]}: {status}")
    scans = (db.query(BugScan, Project).join(Project, Project.id == BugScan.project_id)
             .filter(BugScan.owner_id == user.id).order_by(BugScan.id.desc()).limit(2).all())
    for s, p in scans:
        if s.status == "done":
            lines.append(f"• Bug scan of {p.name}: {(s.summary or {}).get('total', 0)} finding(s)")
        else:
            lines.append(f"• Bug scan of {p.name}: {s.status}")
    if not lines:
        return "You have no repair jobs yet. Start with Projects → upload your code → Find bugs or Report issue."
    return "Your latest activity:\n" + "\n".join(lines) + "\n\nOpen Repair jobs for full details."


def reply_for(db: Session, user: User, text: str) -> tuple[str, bool]:
    """Returns (reply, needs_human)."""
    reply, human = _reply(db, user, text)
    return reply.replace("**", "").replace("*", ""), human


def _reply(db: Session, user: User, text: str) -> tuple[str, bool]:
    key = _match(text)
    if key == "status":
        return _status(db, user), False
    if key == "human":
        return "Sure — " + HUMAN[0].lower() + HUMAN[1:], True
    if key:
        answer = next(a for k, _, a in INTENTS if k == key)
        if key == "fix_bug":
            answer += "\n\n" + _status(db, user)
        return answer, False
    return ("Thanks for your message. I could not match it to a help topic, so I have passed it on. " + HUMAN +
            " Meanwhile: *Find bugs* (project page) scans your code, and *Report issue* gets a bug fixed."), True
