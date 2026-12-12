"""Dashboard statistics computed from the database (no hardcoded numbers)."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from ..models import ACTIVE_STATUSES, Issue, JobEvent, Project, RepairJob, User
from ..serializers import iso, job_summary

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])

SUCCESS = {"WAITING_FOR_APPROVAL", "APPROVED", "PR_CREATED", "COMPLETED", "VERIFIED"}
FAILURE = {"FAILED", "NEEDS_INVESTIGATION"}


def compute_stats(jobs: list[RepairJob], projects: int, issues: int, days: int = 14) -> dict:
    active = {s.value for s in ACTIVE_STATUSES}
    repair_jobs = [j for j in jobs if j.job_type == "repair"]
    fixed = [j for j in repair_jobs if j.status in SUCCESS]
    failed = [j for j in repair_jobs if j.status in FAILURE]
    finished = len(fixed) + len(failed)
    durations = [j.duration_seconds for j in jobs if j.duration_seconds and j.status in SUCCESS]
    now = datetime.now(timezone.utc)

    def day(dt):
        dt = dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        return dt.date()

    labels = [(now - timedelta(days=i)).date() for i in range(days - 1, -1, -1)]
    per_day = defaultdict(lambda: {"submitted": 0, "fixed": 0, "failed": 0, "durations": []})
    for j in jobs:
        per_day[day(j.created_at)]["submitted"] += 1
        if j.status in SUCCESS:
            per_day[day(j.created_at)]["fixed"] += 1
            if j.duration_seconds:
                per_day[day(j.created_at)]["durations"].append(j.duration_seconds)
        elif j.status in FAILURE:
            per_day[day(j.created_at)]["failed"] += 1
    timeline = [{"date": d.isoformat(), "label": d.strftime("%d %b"), "submitted": per_day[d]["submitted"],
                 "fixed": per_day[d]["fixed"], "failed": per_day[d]["failed"],
                 "avg_duration": round(sum(per_day[d]["durations"]) / len(per_day[d]["durations"]), 1)
                 if per_day[d]["durations"] else 0} for d in labels]
    status_counts = Counter(j.status for j in jobs)
    return {
        "total_projects": projects,
        "total_issues": issues,
        "investigating": sum(1 for j in jobs if j.status in active),
        "fixed": len(fixed),
        "failed": len(failed),
        "pending_approvals": sum(1 for j in jobs if j.status == "WAITING_FOR_APPROVAL"),
        "avg_repair_seconds": round(sum(durations) / len(durations), 1) if durations else None,
        "success_rate": round(100 * len(fixed) / finished, 1) if finished else None,
        "status_distribution": [{"status": s, "count": c} for s, c in status_counts.most_common()],
        "timeline": timeline,
        "outcomes": [{"name": "Verified fixes", "value": len(fixed)}, {"name": "Unsuccessful", "value": len(failed)}],
    }


@router.get("")
def dashboard(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    jobs = db.query(RepairJob).filter(RepairJob.owner_id == user.id).all()
    projects = db.query(Project).filter(Project.owner_id == user.id).count()
    issues = db.query(Issue).filter(Issue.owner_id == user.id).count()
    stats = compute_stats(jobs, projects, issues)
    events = (db.query(JobEvent).join(RepairJob).filter(RepairJob.owner_id == user.id)
              .order_by(JobEvent.id.desc()).limit(15).all())
    stats["recent_activity"] = [{"job_id": e.job_id, "status": e.status, "level": e.level, "message": e.message,
                                 "created_at": iso(e.created_at)} for e in events]
    stats["recent_jobs"] = [job_summary(j) for j in sorted(jobs, key=lambda j: j.created_at, reverse=True)[:6]]
    return stats
