"""SQLAlchemy ORM models for Fix Delivery."""
from __future__ import annotations

import enum
import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_job_id() -> str:
    return "FD-" + uuid.uuid4().hex[:10].upper()


class Role(str, enum.Enum):
    customer = "customer"
    admin = "admin"


class JobStatus(str, enum.Enum):
    SUBMITTED = "SUBMITTED"
    ANALYZING = "ANALYZING"
    TWIN_CREATED = "TWIN_CREATED"
    REPRODUCING = "REPRODUCING"
    FIX_GENERATED = "FIX_GENERATED"
    TESTING = "TESTING"
    VERIFIED = "VERIFIED"
    NEEDS_INVESTIGATION = "NEEDS_INVESTIGATION"
    FAILED = "FAILED"
    WAITING_FOR_APPROVAL = "WAITING_FOR_APPROVAL"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    PR_CREATED = "PR_CREATED"
    COMPLETED = "COMPLETED"


TERMINAL_STATUSES = {
    JobStatus.NEEDS_INVESTIGATION,
    JobStatus.FAILED,
    JobStatus.REJECTED,
    JobStatus.COMPLETED,
}
ACTIVE_STATUSES = {
    JobStatus.SUBMITTED,
    JobStatus.ANALYZING,
    JobStatus.TWIN_CREATED,
    JobStatus.REPRODUCING,
    JobStatus.FIX_GENERATED,
    JobStatus.TESTING,
}


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(255), default="")
    company: Mapped[str] = mapped_column(String(255), default="")
    hashed_password: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default=Role.customer.value)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # 6-digit one-time codes (stored hashed) so users can confirm / reset from any device
    verify_code_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    verify_code_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reset_code_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reset_code_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # SMS / WhatsApp alerts when a fix is ready (opt-in)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    notify_sms: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    notify_whatsapp: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    callmebot_apikey: Mapped[str | None] = mapped_column(String(40), nullable=True)  # free WhatsApp alerts (CallMeBot)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    projects: Mapped[list["Project"]] = relationship(back_populates="owner", cascade="all, delete-orphan")


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    language: Mapped[str] = mapped_column(String(40), default="python")
    framework: Mapped[str] = mapped_column(String(40), default="unknown")
    source_type: Mapped[str] = mapped_column(String(20), default="none")  # none|zip|github|demo
    storage_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    github_repo: Mapped[str | None] = mapped_column(String(300), nullable=True)
    github_branch: Mapped[str | None] = mapped_column(String(200), nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    file_count: Mapped[int] = mapped_column(Integer, default=0)
    total_lines: Mapped[int] = mapped_column(Integer, default=0)
    nightly_patch_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    nightly_patch_hour: Mapped[int] = mapped_column(Integer, default=2)
    last_patch_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Data retention: keep | after_delivery | 24h | 7d. Code is stored encrypted with a per-project key
    # (wrapped by the server key); destroying the key makes any leftover copy unreadable.
    retention_policy: Mapped[str] = mapped_column(String(20), default="keep", server_default="keep")
    data_key_wrapped: Mapped[str | None] = mapped_column(Text, nullable=True)
    data_deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    owner: Mapped[User] = relationship(back_populates="projects")
    issues: Mapped[list["Issue"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    jobs: Mapped[list["RepairJob"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    scans: Mapped[list["SecurityScan"]] = relationship(back_populates="project", cascade="all, delete-orphan")


class Issue(Base):
    __tablename__ = "issues"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text, default="")
    error_log: Mapped[str] = mapped_column(Text, default="")
    repro_test: Mapped[str] = mapped_column(Text, default="", server_default="")  # optional failing pytest test
    severity: Mapped[str] = mapped_column(String(20), default="medium")
    category: Mapped[str] = mapped_column(String(40), default="runtime")
    tier: Mapped[str] = mapped_column(String(20), default="standard")
    attachments: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    project: Mapped[Project] = relationship(back_populates="issues")
    jobs: Mapped[list["RepairJob"]] = relationship(back_populates="issue")


class RepairJob(Base):
    __tablename__ = "repair_jobs"
    id: Mapped[str] = mapped_column(String(20), primary_key=True, default=new_job_id)
    job_type: Mapped[str] = mapped_column(String(20), default="repair")  # repair | security_patch
    issue_id: Mapped[int | None] = mapped_column(ForeignKey("issues.id", ondelete="CASCADE"), nullable=True, index=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(30), default=JobStatus.SUBMITTED.value, index=True)
    progress: Mapped[int] = mapped_column(Integer, default=0)
    ai_provider: Mapped[str] = mapped_column(String(20), default="mock")
    ai_model: Mapped[str] = mapped_column(String(100), default="")
    demo_mode: Mapped[bool] = mapped_column(Boolean, default=False)
    runner: Mapped[str] = mapped_column(String(20), default="")
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    investigation_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    patch_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    security_warnings: Mapped[list] = mapped_column(JSON, default=list)
    injection_findings: Mapped[list] = mapped_column(JSON, default=list)
    localization: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # Bug Region Isolation result
    repair_search: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # built-in repair engine log
    quality: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # fix quality / standards report
    pr_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    pr_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pr_branch: Mapped[str | None] = mapped_column(String(200), nullable=True)
    pr_state: Mapped[str | None] = mapped_column(String(30), nullable=True)
    commit_sha: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)

    project: Mapped[Project] = relationship(back_populates="jobs")
    issue: Mapped[Issue | None] = relationship(back_populates="jobs")
    events: Mapped[list["JobEvent"]] = relationship(
        back_populates="job", cascade="all, delete-orphan", order_by="JobEvent.id"
    )
    twins: Mapped[list["TwinEnvironment"]] = relationship(back_populates="job", cascade="all, delete-orphan")
    analyses: Mapped[list["AIAnalysis"]] = relationship(back_populates="job", cascade="all, delete-orphan")
    code_changes: Mapped[list["CodeChange"]] = relationship(back_populates="job", cascade="all, delete-orphan")
    test_results: Mapped[list["TestResult"]] = relationship(
        back_populates="job", cascade="all, delete-orphan", order_by="TestResult.id"
    )
    reports: Mapped[list["VerificationReport"]] = relationship(back_populates="job", cascade="all, delete-orphan")
    approvals: Mapped[list["ApprovalRecord"]] = relationship(back_populates="job", cascade="all, delete-orphan")


class JobEvent(Base):
    __tablename__ = "job_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("repair_jobs.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(30))
    stage: Mapped[str] = mapped_column(String(40), default="")
    level: Mapped[str] = mapped_column(String(10), default="info")  # info|success|warning|error
    message: Mapped[str] = mapped_column(Text)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    job: Mapped[RepairJob] = relationship(back_populates="events")


class TwinEnvironment(Base):
    __tablename__ = "twin_environments"
    id: Mapped[int] = mapped_column(primary_key=True)
    twin_id: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("repair_jobs.id", ondelete="CASCADE"), index=True)
    runner: Mapped[str] = mapped_column(String(20))
    image: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[str] = mapped_column(String(20), default="creating")  # creating|ready|destroyed|failed
    workspace_path: Mapped[str] = mapped_column(String(500), default="")
    cpu_limit: Mapped[str] = mapped_column(String(20), default="")
    memory_limit: Mapped[str] = mapped_column(String(20), default="")
    network: Mapped[str] = mapped_column(String(40), default="none")
    timeout_seconds: Mapped[int] = mapped_column(Integer, default=180)
    files_copied: Mapped[int] = mapped_column(Integer, default=0)
    files_excluded: Mapped[list] = mapped_column(JSON, default=list)
    mocks: Mapped[list] = mapped_column(JSON, default=list)
    synthetic_env_keys: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    destroyed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deletion_record: Mapped[dict] = mapped_column(JSON, default=dict)

    job: Mapped[RepairJob] = relationship(back_populates="twins")


class AIAnalysis(Base):
    __tablename__ = "ai_analyses"
    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("repair_jobs.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(20))
    model: Mapped[str] = mapped_column(String(100), default="")
    is_mock: Mapped[bool] = mapped_column(Boolean, default=False)
    error_summary: Mapped[str] = mapped_column(Text, default="")
    root_cause: Mapped[str] = mapped_column(Text, default="")
    explanation: Mapped[str] = mapped_column(Text, default="")
    affected_files: Mapped[list] = mapped_column(JSON, default=list)
    affected_functions: Mapped[list] = mapped_column(JSON, default=list)
    proposed_solution: Mapped[str] = mapped_column(Text, default="")
    potential_risks: Mapped[list] = mapped_column(JSON, default=list)
    recommended_tests: Mapped[list] = mapped_column(JSON, default=list)
    complexity: Mapped[str] = mapped_column(String(20), default="medium")
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    verified_by_tests: Mapped[bool] = mapped_column(Boolean, default=False)
    raw: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    job: Mapped[RepairJob] = relationship(back_populates="analyses")


class CodeChange(Base):
    __tablename__ = "code_changes"
    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("repair_jobs.id", ondelete="CASCADE"), index=True)
    file_path: Mapped[str] = mapped_column(String(500))
    change_type: Mapped[str] = mapped_column(String(20), default="modified")
    diff: Mapped[str] = mapped_column(Text, default="")
    before_content: Mapped[str] = mapped_column(Text, default="")
    after_content: Mapped[str] = mapped_column(Text, default="")
    lines_added: Mapped[int] = mapped_column(Integer, default=0)
    lines_removed: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    job: Mapped[RepairJob] = relationship(back_populates="code_changes")


class TestResult(Base):
    __tablename__ = "test_results"
    __test__ = False  # keep pytest from collecting this model
    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("repair_jobs.id", ondelete="CASCADE"), index=True)
    phase: Mapped[str] = mapped_column(String(10))  # before|after
    suite: Mapped[str] = mapped_column(String(20))  # reproduction|regression
    outcome: Mapped[str] = mapped_column(String(20))  # passed|failed|error|skipped
    total: Mapped[int] = mapped_column(Integer, default=0)
    passed: Mapped[int] = mapped_column(Integer, default=0)
    failed: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[int] = mapped_column(Integer, default=0)
    duration_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    exit_code: Mapped[int] = mapped_column(Integer, default=0)
    tests: Mapped[list] = mapped_column(JSON, default=list)
    log: Mapped[str] = mapped_column(Text, default="")
    executed: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    job: Mapped[RepairJob] = relationship(back_populates="test_results")


class VerificationReport(Base):
    __tablename__ = "verification_reports"
    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("repair_jobs.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(30))  # VERIFIED|FAILED|NOT_REPRODUCED
    summary: Mapped[str] = mapped_column(Text, default="")
    checks: Mapped[list] = mapped_column(JSON, default=list)
    repro_before: Mapped[str] = mapped_column(String(20), default="")
    repro_after: Mapped[str] = mapped_column(String(20), default="")
    regression_before: Mapped[dict] = mapped_column(JSON, default=dict)
    regression_after: Mapped[dict] = mapped_column(JSON, default=dict)
    modified_files: Mapped[list] = mapped_column(JSON, default=list)
    reproduction_test: Mapped[str] = mapped_column(Text, default="")
    signature: Mapped[str] = mapped_column(String(128), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    job: Mapped[RepairJob] = relationship(back_populates="reports")


class BugScan(Base):
    """Automatic bug scan of a project (static analysis + runtime checks in an Error Twin)."""

    __tablename__ = "bug_scans"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="running")  # running | done | failed
    findings: Mapped[list] = mapped_column(JSON, default=list)
    summary: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SecurityScan(Base):
    __tablename__ = "security_scans"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    job_id: Mapped[str | None] = mapped_column(ForeignKey("repair_jobs.id", ondelete="SET NULL"), nullable=True)
    scan_type: Mapped[str] = mapped_column(String(20), default="project")  # project|patch|nightly
    status: Mapped[str] = mapped_column(String(20), default="completed")
    risk_level: Mapped[str] = mapped_column(String(20), default="low")
    tools_run: Mapped[list] = mapped_column(JSON, default=list)
    tools_unavailable: Mapped[list] = mapped_column(JSON, default=list)
    findings: Mapped[list] = mapped_column(JSON, default=list)
    counts: Mapped[dict] = mapped_column(JSON, default=dict)
    recommended_upgrades: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    project: Mapped[Project] = relationship(back_populates="scans")


class GitHubConnection(Base):
    __tablename__ = "github_connections"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    username: Mapped[str] = mapped_column(String(200))
    encrypted_token: Mapped[str] = mapped_column(Text)
    scopes: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ApprovalRecord(Base):
    __tablename__ = "approval_records"
    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("repair_jobs.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    decision: Mapped[str] = mapped_column(String(20))  # approved|rejected
    feedback: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    job: Mapped[RepairJob] = relationship(back_populates="approvals")


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20), default="info")  # info|success|warning|error
    title: Mapped[str] = mapped_column(String(300))
    message: Mapped[str] = mapped_column(Text, default="")
    link: Mapped[str | None] = mapped_column(String(300), nullable=True)
    read: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    action: Mapped[str] = mapped_column(String(100), index=True)
    entity_type: Mapped[str] = mapped_column(String(50), default="")
    entity_id: Mapped[str] = mapped_column(String(50), default="")
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    ip_address: Mapped[str] = mapped_column(String(64), default="")
    security_relevant: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class AIUsage(Base):
    __tablename__ = "ai_usage"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    job_id: Mapped[str | None] = mapped_column(ForeignKey("repair_jobs.id", ondelete="SET NULL"), nullable=True)
    provider: Mapped[str] = mapped_column(String(20))
    model: Mapped[str] = mapped_column(String(100), default="")
    purpose: Mapped[str] = mapped_column(String(40))  # analysis|reproduction|fix
    is_mock: Mapped[bool] = mapped_column(Boolean, default=False)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    success: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Invoice(Base):
    """One invoice per verified repair delivery. Created when the customer approves a verified fix."""

    __tablename__ = "invoices"
    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(30), unique=True, index=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("repair_jobs.id", ondelete="CASCADE"), unique=True, index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    tier: Mapped[str] = mapped_column(String(20))
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    list_amount: Mapped[int] = mapped_column(Integer)  # in rupees
    discount_amount: Mapped[int] = mapped_column(Integer, default=0)
    amount_due: Mapped[int] = mapped_column(Integer)
    discount_reason: Mapped[str] = mapped_column(String(300), default="")
    promised_by: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    on_time: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending|paid|waived
    payment_mode: Mapped[str] = mapped_column(String(20), default="test")  # razorpay|test
    provider_order_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    provider_payment_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    coupon_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    coupon_discount: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Subscription(Base):
    """Monthly subscription. UPI-QR payments start as pending_verification until an admin confirms the
    transaction reference; Razorpay payments are verified by signature and activate immediately."""

    __tablename__ = "subscriptions"
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    plan: Mapped[str] = mapped_column(String(30))  # fix_patch | patch_guard
    services: Mapped[int] = mapped_column(Integer, default=1)
    months: Mapped[int] = mapped_column(Integer, default=1)
    amount: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    method: Mapped[str] = mapped_column(String(20))  # upi_qr | razorpay | test
    reference: Mapped[str] = mapped_column(String(100), default="")  # UPI UTR / Razorpay payment id
    provider_order_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="pending_payment")
    # pending_payment | pending_verification | active | rejected | expired
    admin_note: Mapped[str] = mapped_column(String(500), default="")
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    coupon_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    coupon_discount: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Coupon(Base):
    """Discount code entered at checkout (e.g. STUDENT20). Percent or flat rupee discount."""

    __tablename__ = "coupons"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    description: Mapped[str] = mapped_column(String(200), default="")
    percent_off: Mapped[int] = mapped_column(Integer, default=0)
    flat_off: Mapped[int] = mapped_column(Integer, default=0)
    applies_to: Mapped[str] = mapped_column(String(20), default="all")  # all | fixes | subscriptions
    max_uses: Mapped[int] = mapped_column(Integer, default=0)  # 0 = unlimited
    used_count: Mapped[int] = mapped_column(Integer, default=0)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Review(Base):
    """Customer rating for a delivered (approved and paid) fix. One per job."""

    __tablename__ = "reviews"
    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("repair_jobs.id", ondelete="CASCADE"), unique=True, index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    rating: Mapped[int] = mapped_column(Integer)
    comment: Mapped[str] = mapped_column(Text, default="")
    display_name: Mapped[str] = mapped_column(String(120), default="")
    tier: Mapped[str] = mapped_column(String(20), default="")
    hidden: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SupportMessage(Base):
    """Live support chat. One thread per customer (thread_user_id); sender is customer or admin."""

    __tablename__ = "support_messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    thread_user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    sender: Mapped[str] = mapped_column(String(20))  # customer | admin
    body: Mapped[str] = mapped_column(Text)
    read_by_customer: Mapped[bool] = mapped_column(Boolean, default=False)
    read_by_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class DeletionCertificate(Base):
    """Signed proof that a customer's project data was erased from this server."""
    __tablename__ = "deletion_certificates"
    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), nullable=True, index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    project_name: Mapped[str] = mapped_column(String(200), default="")
    reason: Mapped[str] = mapped_column(String(40), default="manual")  # manual|after_delivery|24h|7d
    items: Mapped[dict] = mapped_column(JSON, default=dict)
    key_destroyed: Mapped[bool] = mapped_column(Boolean, default=False)
    signature: Mapped[str] = mapped_column(String(128), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
