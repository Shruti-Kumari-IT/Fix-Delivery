from __future__ import annotations

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .database import get_db
from .models import Project, RepairJob, Role, User
from .security import decode_token

bearer = HTTPBearer(auto_error=False)


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    if creds is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    payload = decode_token(creds.credentials)
    if not payload:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token")
    user = db.get(User, int(payload["sub"]))
    if not user or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account not found or disabled")
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != Role.admin.value:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Administrator access required")
    return user


def get_owned_project(project_id: int, user: User, db: Session) -> Project:
    project = db.get(Project, project_id)
    # Return 404 (not 403) so users cannot probe for other customers' project IDs.
    if not project or (project.owner_id != user.id and user.role != Role.admin.value):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found")
    return project


def get_owned_job(job_id: str, user: User, db: Session) -> RepairJob:
    job = db.get(RepairJob, job_id)
    if not job or (job.owner_id != user.id and user.role != Role.admin.value):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Repair job not found")
    return job
