"""
ORM layer, modelling for the database - All 37 tables from EraMatch initial schema with date 2/3/26 (v1.2)
"""

from datetime import datetime, date
from decimal import Decimal
from enum import Enum
from typing import Any
from uuid import UUID, uuid4

from sqlmodel import Field, SQLModel, Relationship, Column
from sqlalchemy import Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, BYTEA, ARRAY, UUID as PG_UUID, INET
from sqlalchemy import String, Numeric


class UserRole(str, Enum):
    ADMIN = "admin"
    HR = "hr"
    TECHNICAL = "technical"


class ApplicationStatus(str, Enum):
    APPLIED = "applied"
    SCREENING = "screening"
    OFFERED = "offered"
    HIRED = "hired"
    REJECTED = "rejected"
    HOLDED = "holded"
    WITHDRAWN = "withdrawn"


class PositionStatus(str, Enum):
    OPEN = "open"
    CLOSED = "closed"
    PENDING = "pending"
    REJECTED = "rejected"
    TECHNICAL_REVIEW = "technical_review"


class ProjectStatus(str, Enum):
    ACTIVE = "active"
    CLOSED = "closed"
    PENDING = "pending"
    REJECTED = "rejected"


class StageStatus(str, Enum):
    NOT_STARTED = "not_started"
    ACTIVE = "active"
    CLOSED = "closed"


class ProgressStatus(str, Enum):
    LOCKED = "locked"
    UNLOCKED = "unlocked"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"


class QuestionType(str, Enum):
    MCQ = "mcq"
    ESSAY = "essay"
    CODING = "coding"


class InterviewType(str, Enum):
    RECORDED = "recorded"
    LIVE_AI = "live_ai"


class FlagSeverity(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class OfferStatus(str, Enum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    DECLINED = "declined"
    EXPIRED = "expired"


# =============================================================================
# BASE MODEL
# =============================================================================


class BaseModel(SQLModel):
    # Base class without any default fields to avoid "UndefinedColumnError"
    pass


# SECTION 1: organization and users


class SubscriptionPlan(BaseModel, table=True):
    __tablename__ = "subscription_plans"

    id: UUID = Field(
        default_factory=uuid4,
        alias="plan_id",
        sa_column=Column("plan_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    name: str = Field(max_length=100, unique=True)
    monthly_price: Decimal = Field(max_digits=10, decimal_places=2)
    features_json: dict = Field(default_factory=dict, sa_column=Column(JSONB))
    limits_json: dict = Field(default_factory=dict, sa_column=Column(JSONB))
    created_at: datetime = Field(default_factory=datetime.utcnow)


class Organization(BaseModel, table=True):
    __tablename__ = "organizations"

    id: UUID = Field(
        default_factory=uuid4,
        alias="organization_id",
        sa_column=Column("organization_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    plan_id: UUID | None = Field(default=None, foreign_key="subscription_plans.plan_id")
    organization_name: str = Field(max_length=255)
    organization_size: str | None = Field(default=None, max_length=50)
    business_domain: str | None = Field(default=None, max_length=100)
    admin_email: str = Field(max_length=255, unique=True)
    admin_password_hash: str = Field(max_length=255)
    subscription_status: str = Field(default="active", max_length=20)
    settings: dict = Field(default_factory=dict, sa_column=Column(JSONB))
    created_at: datetime = Field(default_factory=datetime.utcnow)
    is_deleted: bool = Field(default=False)


class OrganizationDepartment(BaseModel, table=True):
    __tablename__ = "organization_departments"

    id: UUID = Field(
        default_factory=uuid4,
        alias="department_id",
        sa_column=Column("department_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    organization_id: UUID = Field(foreign_key="organizations.organization_id")
    name: str = Field(max_length=100)
    created_at: datetime = Field(default_factory=datetime.utcnow)


class OrganizationUser(BaseModel, table=True):
    __tablename__ = "organization_users"

    id: UUID = Field(
        default_factory=uuid4,
        alias="user_id",
        sa_column=Column("user_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    organization_id: UUID = Field(foreign_key="organizations.organization_id")
    department_id: UUID | None = Field(
        default=None, foreign_key="organization_departments.department_id"
    )
    email: str = Field(max_length=255, unique=True)
    password_hash: str = Field(max_length=255)
    first_name: str = Field(max_length=100)
    last_name: str = Field(max_length=100)
    role: str = Field(max_length=50)  # HR, Technical, Admin
    status: str = Field(default="active", max_length=20)
    avatar_url: str | None = Field(default=None, max_length=500)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    last_login_at: datetime | None = Field(default=None)
    is_deleted: bool = Field(default=False)

    @property
    def user_id(self) -> UUID:
        """Backward-compatible alias for code paths that still read user_id."""
        return self.id


class UserPermission(BaseModel, table=True):
    __tablename__ = "user_permissions"

    # Override default 'id'
    id: UUID = Field(
        default_factory=uuid4,
        alias="permission_id",
        sa_column=Column("permission_id", PG_UUID(as_uuid=True), primary_key=True),
    )

    user_id: UUID = Field(foreign_key="organization_users.user_id", unique=True)
    can_manage_positions: bool = Field(default=False)
    can_manage_users: bool = Field(default=False)
    can_manage_candidates: bool = Field(default=False)
    can_view_analytics: bool = Field(default=True)
    can_export_data: bool = Field(default=False)
    technical_admin: bool = Field(default=False, sa_column_kwargs={"server_default": "false"})
    custom_permissions: dict = Field(default_factory=dict, sa_column=Column(JSONB))


class OrganizationUserSettings(BaseModel, table=True):
    """Preferences and configurations for organization users (Recruiters/HR)."""

    __tablename__ = "organization_user_settings"

    id: UUID = Field(
        default_factory=uuid4,
        alias="settings_id",
        sa_column=Column("settings_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    user_id: UUID = Field(foreign_key="organization_users.user_id", unique=True)

    # Notification Preferences
    email_notifications: bool = Field(default=True)
    new_member_requests: bool = Field(default=True)
    project_updates: bool = Field(default=True)
    weekly_summary: bool = Field(default=False)

    # Security Settings
    two_factor_auth: bool = Field(default=False)
    session_timeout: bool = Field(default=True)

    # AI Pipeline Configuration (JSONB)
    ai_pipeline_config: dict | None = Field(default=None, sa_column=Column(JSONB))

    # Workflow Settings
    bypass_admin_approval: bool = Field(default=False)

    updated_at: datetime = Field(default_factory=datetime.utcnow)


class FilterTemplate(BaseModel, table=True):
    """Persistent saved filter templates for candidates."""

    __tablename__ = "filter_templates"

    id: UUID = Field(
        default_factory=uuid4,
        alias="template_id",
        sa_column=Column("template_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    user_id: UUID = Field(foreign_key="organization_users.user_id")
    name: str = Field(max_length=255)
    filters: dict = Field(default_factory=dict, sa_column=Column(JSONB))
    created_at: datetime = Field(default_factory=datetime.utcnow)


class PaymentMethod(BaseModel, table=True):
    __tablename__ = "payment_methods"

    id: UUID = Field(
        default_factory=uuid4,
        alias="payment_id",
        sa_column=Column("payment_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    organization_id: UUID = Field(foreign_key="organizations.organization_id")
    card_brand: str | None = Field(default=None, max_length=20)
    last4: str = Field(max_length=4)
    expiry_date: str = Field(max_length=7)  # MM/YYYY
    is_default: bool = Field(default=False)
    stripe_payment_method_id: str | None = Field(default=None, max_length=255)
    created_at: datetime = Field(default_factory=datetime.utcnow)


# ================= SECTION 2: projects and positions ==============
class Project(BaseModel, table=True):
    __tablename__ = "projects"

    id: UUID = Field(
        default_factory=uuid4,
        alias="project_id",
        sa_column=Column("project_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    organization_id: UUID = Field(foreign_key="organizations.organization_id")
    created_by_user_id: UUID | None = Field(
        default=None, foreign_key="organization_users.user_id"
    )
    name: str = Field(max_length=255)
    description: str | None = Field(default=None, sa_column=Column(Text))
    status: str = Field(default="active", max_length=20)
    target_hire_count: int = Field(default=1)
    budget: Decimal | None = Field(default=None)
    start_date: date | None = Field(default=None)
    end_date: date | None = Field(default=None)
    priority: str = Field(default="medium", max_length=20)  # low, medium, high, urgent
    department: str | None = Field(default=None, max_length=100)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    closed_at: datetime | None = Field(default=None)
    is_deleted: bool = Field(default=False)


class ProjectAccess(BaseModel, table=True):
    __tablename__ = "project_access"

    id: UUID = Field(
        default_factory=uuid4,
        alias="access_id",
        sa_column=Column("access_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    project_id: UUID = Field(foreign_key="projects.project_id")
    user_id: UUID = Field(foreign_key="organization_users.user_id")
    access_level: str = Field(default="viewer", max_length=20)
    granted_at: datetime = Field(default_factory=datetime.utcnow)


class Position(SQLModel, table=True):
    """Position - uses position_id as primary key."""

    __tablename__ = "positions"

    id: UUID = Field(
        default_factory=uuid4,
        alias="position_id",
        sa_column=Column("position_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    project_id: UUID = Field(foreign_key="projects.project_id")
    organization_id: UUID = Field(foreign_key="organizations.organization_id")
    job_title: str = Field(max_length=255)
    job_description: str | None = Field(default=None, sa_column=Column(Text))
    required_skills: list[str] = Field(default_factory=list, sa_column=Column(JSONB))
    experience_level: str | None = Field(default=None, max_length=20)
    work_type: str | None = Field(default=None, max_length=20)
    location: str | None = Field(default=None, max_length=255)
    salary_min: Decimal | None = Field(default=None)
    salary_max: Decimal | None = Field(default=None)
    salary_currency: str | None = Field(default="USD", max_length=3)
    employment_type: str = Field(
        default="full-time", max_length=30
    )  # full-time, part-time, contract, internship
    location_type: str = Field(
        default="remote", max_length=20
    )  # remote, hybrid, on-site
    location_data: dict | None = Field(
        default=None, sa_column=Column(JSONB)
    )  # office address, remote requirements
    years_of_experience: int = Field(default=0)
    education_level: str | None = Field(default=None, max_length=100)
    benefits: list = Field(default_factory=list, sa_column=Column(JSONB))
    jd_hdeval_qag: dict | None = Field(default=None, sa_column=Column(JSONB))
    jd_keywords: dict | None = Field(
        default=None, sa_column=Column(JSONB)
    )  # LLM-extracted keyword groups
    jd_embedding: list | None = Field(default=None, sa_column=Column(JSONB))
    status: str = Field(default="open", max_length=20)
    assigned_hr_id: UUID | None = Field(
        default=None, foreign_key="organization_users.user_id"
    )
    assigned_tech_id: UUID | None = Field(
        default=None, foreign_key="organization_users.user_id"
    )
    created_at: datetime = Field(default_factory=datetime.utcnow)
    is_deleted: bool = Field(default=False)


# =============================================================================
# SECTION 3: GROUPS & PIPELINE CONFIG (3 Tables)
# =============================================================================


class CandidateGroup(SQLModel, table=True):
    """Candidate group - uses group_id as primary key."""

    __tablename__ = "candidate_groups"

    id: UUID = Field(
        default_factory=uuid4,
        alias="group_id",
        sa_column=Column("group_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    position_id: UUID = Field(foreign_key="positions.position_id")
    organization_id: UUID = Field(foreign_key="organizations.organization_id")
    group_name: str = Field(max_length=100)
    assigned_hr_id: UUID | None = Field(
        default=None, foreign_key="organization_users.user_id"
    )
    assigned_tech_id: UUID | None = Field(
        default=None, foreign_key="organization_users.user_id"
    )
    status: str = Field(default="active", max_length=20)
    created_by_user_id: UUID | None = Field(
        default=None, foreign_key="organization_users.user_id"
    )
    created_at: datetime = Field(default_factory=datetime.utcnow)
    filtration_flow: list | None = Field(default=None, sa_column=Column(JSONB))


class GroupStageConfig(SQLModel, table=True):
    """Group pipeline stage configuration - maps to group_pipeline_stages table."""

    __tablename__ = "group_pipeline_stages"

    stage_id: UUID = Field(default_factory=uuid4, primary_key=True)
    group_id: UUID = Field(foreign_key="candidate_groups.group_id")
    organization_id: UUID = Field(foreign_key="organizations.organization_id")
    stage_type: str = Field(max_length=30)  # assessment, ai_interview, live_interview
    stage_order: int
    stage_name: str | None = Field(default=None, max_length=100)
    config_id: UUID | None = Field(
        default=None
    )  # FK to ai_interview_configs or assessments
    acceptance_criteria: dict | None = Field(default=None, sa_column=Column(JSONB))
    state: str = Field(default="not_started", max_length=20)
    started_at: datetime | None = Field(default=None)
    closed_at: datetime | None = Field(default=None)
    started_by_user_id: UUID | None = Field(
        default=None, foreign_key="organization_users.user_id"
    )
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class CandidateStageProgress(SQLModel, table=True):
    """Tracks each candidate's progress through pipeline stages - maps to candidate_pipeline_progress."""

    __tablename__ = "candidate_pipeline_progress"

    progress_id: UUID = Field(default_factory=uuid4, primary_key=True)
    application_id: UUID = Field(foreign_key="candidate_applications.application_id")
    stage_id: UUID = Field(foreign_key="group_pipeline_stages.stage_id")
    status: str = Field(default="locked", max_length=20)
    session_id: UUID | None = Field(default=None)
    session_type: str | None = Field(default=None, max_length=30)
    score: Decimal | None = Field(default=None)
    max_score: Decimal | None = Field(default=None)
    passed: bool | None = Field(default=None)
    unlocked_at: datetime | None = Field(default=None)
    started_at: datetime | None = Field(default=None)
    completed_at: datetime | None = Field(default=None)
    acceptance_result: dict | None = Field(default=None, sa_column=Column(JSONB))
    # written only by app/services/results.py, like score and passed above
    grading_status: str = Field(
        default="not_started", max_length=20, sa_column_kwargs={"server_default": "not_started"}
    )
    ai_score: Decimal | None = Field(default=None)
    human_score: Decimal | None = Field(default=None)
    human_score_reason: str | None = Field(default=None, sa_column=Column(Text))
    human_score_by: UUID | None = Field(default=None, foreign_key="organization_users.user_id")
    human_score_at: datetime | None = Field(default=None)
    pass_mark: Decimal | None = Field(default=None)
    grading_error: str | None = Field(default=None, sa_column=Column(Text))
    grading_meta: dict | None = Field(default=None, sa_column=Column(JSONB))
    decision: str = Field(
        default="undecided", max_length=20, sa_column_kwargs={"server_default": "undecided"}
    )
    decision_reason: str | None = Field(default=None, sa_column=Column(Text))
    decision_by: UUID | None = Field(default=None, foreign_key="organization_users.user_id")
    decision_at: datetime | None = Field(default=None)
    decision_sent_at: datetime | None = Field(default=None)
    result_origin: str | None = Field(default=None, max_length=10)  # ai, human, unknown
    # extra time given by a recruiter, also after the stage is closed
    extended_until: datetime | None = Field(default=None)


# =============================================================================
# SECTION 4: CANDIDATES (3 Tables)
# =============================================================================


class CandidateProfile(SQLModel, table=True):
    """Candidate profile - uses candidate_id as primary key (not inherited id)."""

    __tablename__ = "candidate_profiles"

    id: UUID = Field(
        default_factory=uuid4,
        alias="candidate_id",
        sa_column=Column("candidate_id", PG_UUID(as_uuid=True), primary_key=True),
    )

    @property
    def candidate_id(self) -> UUID:
        """Expose candidate_id as a property (alias for id) for backward compatibility."""
        return self.id

    organization_id: UUID = Field(foreign_key="organizations.organization_id")
    email: str = Field(max_length=255)
    full_name: str = Field(max_length=255)
    phone: str | None = Field(default=None, max_length=50)
    location: str | None = Field(default=None, max_length=100)
    linkedin_url: str | None = Field(default=None, max_length=500)
    github_url: str | None = Field(default=None, max_length=500)
    portfolio_url: str | None = Field(default=None, max_length=500)
    username: str | None = Field(default=None, max_length=100, sa_column_kwargs={"unique": True})
    password_hash: str | None = Field(default=None, max_length=255)
    avatar_url: str | None = Field(default=None, max_length=500)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    is_deleted: bool = Field(default=False)


class CandidateApplication(SQLModel, table=True):
    """Candidate application - uses application_id as primary key."""

    __tablename__ = "candidate_applications"

    id: UUID = Field(
        default_factory=uuid4,
        alias="application_id",
        sa_column=Column("application_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    candidate_id: UUID = Field(foreign_key="candidate_profiles.candidate_id")
    position_id: UUID = Field(foreign_key="positions.position_id")
    group_id: UUID | None = Field(default=None, foreign_key="candidate_groups.group_id")
    organization_id: UUID = Field(foreign_key="organizations.organization_id")
    resume_url: str | None = Field(default=None, max_length=500)
    cover_letter: str | None = Field(default=None, sa_column=Column(Text))
    source: str | None = Field(default=None, max_length=50)
    status: str = Field(default="applied", max_length=30)
    applied_at: datetime = Field(default_factory=datetime.utcnow)
    is_deleted: bool = Field(default=False)


class RecruiterNote(BaseModel, table=True):
    __tablename__ = "recruiter_notes"

    id: UUID = Field(
        default_factory=uuid4,
        alias="note_id",
        sa_column=Column("note_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    application_id: UUID = Field(foreign_key="candidate_applications.application_id")
    author_id: UUID | None = Field(default=None, foreign_key="organization_users.user_id")
    content: str = Field(sa_column=Column(Text))
    tags: list | None = Field(default=None, sa_column=Column(ARRAY(String)))
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


# =============================================================================
# SECTION 5: QUESTION BANK (2 Tables)
# =============================================================================


class QuestionBank(BaseModel, table=True):
    __tablename__ = "question_bank"

    id: UUID = Field(
        default_factory=uuid4,
        alias="question_id",
        sa_column=Column("question_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    organization_id: UUID = Field(foreign_key="organizations.organization_id")
    question_type: str = Field(max_length=20)  # mcq, essay, coding
    question_text: str = Field(sa_column=Column(Text))
    question_config: dict = Field(sa_column=Column(JSONB))
    correct_answer: dict | None = Field(default=None, sa_column=Column(JSONB))
    category: str | None = Field(default=None, max_length=50)
    difficulty: int | None = Field(default=None)
    tags: list | None = Field(default=None, sa_column=Column(ARRAY(String)))
    points: int = Field(default=10)
    created_by_user_id: UUID | None = Field(
        default=None, foreign_key="organization_users.user_id"
    )
    usage_count: int = Field(default=0)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime | None = Field(default=None)
    is_deleted: bool = Field(default=False)
    is_base_question: bool = Field(default=True)
    parent_question_id: UUID | None = Field(default=None)
    quality_score: int | None = Field(default=None)
    source: str | None = Field(default=None, max_length=50)
    # draft | reviewed | approved, only approved ones reach assessments
    status: str = Field(default="approved", max_length=10, sa_column_kwargs={"server_default": "approved"})
    checks: list | None = Field(default=None, sa_column=Column(JSONB))
    version: int = Field(default=1, sa_column_kwargs={"server_default": "1"})
    approved_by_user_id: UUID | None = Field(default=None, foreign_key="organization_users.user_id")
    approved_at: datetime | None = Field(default=None)


class QuestionBankFavorite(BaseModel, table=True):
    __tablename__ = "question_bank_favorites"

    id: UUID = Field(
        default_factory=uuid4,
        alias="favorite_id",
        sa_column=Column("favorite_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    question_id: UUID = Field(foreign_key="question_bank.question_id")
    user_id: UUID = Field(foreign_key="organization_users.user_id")
    created_at: datetime = Field(default_factory=datetime.utcnow)


class QuestionImportJob(SQLModel, table=True):
    """
    Tracks an AI-powered question import job.
    A job goes through: pending → processing → completed | failed
    Draft questions are stored in JSONB until the recruiter approves them.
    """

    __tablename__ = "question_import_jobs"

    id: UUID = Field(
        default_factory=uuid4,
        alias="job_id",
        sa_column=Column("job_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    organization_id: UUID = Field(foreign_key="organizations.organization_id")
    created_by_user_id: UUID | None = Field(default=None, foreign_key="organization_users.user_id")

    # Status lifecycle
    status: str = Field(
        default="pending", max_length=20
    )  # pending|processing|completed|failed
    import_type: str = Field(max_length=30)  # generative|csv|extraction

    # Source file info
    source_filename: str | None = Field(default=None, max_length=255)

    # AI results stored as JSONB until recruiter approves
    draft_questions: list | None = Field(default=None, sa_column=Column(JSONB))
    critic_stats: dict | None = Field(default=None, sa_column=Column(JSONB))

    # Progress counters
    total_generated: int = Field(default=0)
    total_flagged: int = Field(default=0)
    total_approved: int = Field(default=0)

    error_message: str | None = Field(default=None, sa_column=Column(Text))
    created_at: datetime = Field(default_factory=datetime.utcnow)
    completed_at: datetime | None = Field(default=None)


class GitHubAnalysisJob(SQLModel, table=True):
    """
    Tracks GitHub profile analysis and GitHub-inspired question generation jobs.
    Lifecycle: pending -> processing -> completed|failed|cancelled
    """

    __tablename__ = "github_analysis_jobs"

    id: UUID = Field(
        default_factory=uuid4,
        alias="job_id",
        sa_column=Column("job_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    organization_id: UUID = Field(foreign_key="organizations.organization_id")
    candidate_id: UUID = Field(foreign_key="candidate_profiles.candidate_id")
    created_by_user_id: UUID | None = Field(default=None, foreign_key="organization_users.user_id")

    status: str = Field(default="pending", max_length=20)
    github_url: str | None = Field(default=None, max_length=500)

    analysis_data: dict | None = Field(default=None, sa_column=Column(JSONB))
    generated_questions: list | None = Field(default=None, sa_column=Column(JSONB))
    total_generated: int = Field(default=0)

    error_message: str | None = Field(default=None, sa_column=Column(Text))
    created_at: datetime = Field(default_factory=datetime.utcnow)
    completed_at: datetime | None = Field(default=None)


class QAGProcessingJob(SQLModel, table=True):
    """
    Tracks HD Eval + QAG processing jobs.
    Lifecycle: pending -> processing -> completed|failed|cancelled
    """

    __tablename__ = "qag_processing_jobs"

    id: UUID = Field(
        default_factory=uuid4,
        alias="job_id",
        sa_column=Column("job_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    organization_id: UUID = Field(foreign_key="organizations.organization_id")
    position_id: UUID = Field(foreign_key="positions.position_id")
    application_id: UUID | None = Field(
        default=None, foreign_key="candidate_applications.application_id"
    )
    candidate_id: UUID | None = Field(
        default=None, foreign_key="candidate_profiles.candidate_id"
    )
    created_by_user_id: UUID | None = Field(
        default=None, foreign_key="organization_users.user_id"
    )

    job_type: str = Field(max_length=40)  # qag_generation|qag_resume_correction
    status: str = Field(
        default="pending", max_length=20
    )  # pending|processing|completed|failed|cancelled

    source_provider: str | None = Field(default=None, max_length=80)
    total_items: int = Field(default=0)
    processed_items: int = Field(default=0)
    summary: dict | None = Field(default=None, sa_column=Column(JSONB))

    error_message: str | None = Field(default=None, sa_column=Column(Text))
    created_at: datetime = Field(default_factory=datetime.utcnow)
    started_at: datetime | None = Field(default=None)
    completed_at: datetime | None = Field(default=None)


# =============================================================================
# SECTION 6: ASSESSMENT CONFIG & SESSIONS (4 Tables)
# =============================================================================


class Assessment(BaseModel, table=True):
    __tablename__ = "assessments"

    id: UUID = Field(
        default_factory=uuid4,
        alias="assessment_id",
        sa_column=Column("assessment_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    organization_id: UUID = Field(foreign_key="organizations.organization_id")
    position_id: UUID | None = Field(default=None, foreign_key="positions.position_id")
    group_id: UUID | None = Field(default=None, foreign_key="candidate_groups.group_id")
    title: str = Field(max_length=255)
    description: str | None = Field(default=None, sa_column=Column(Text))
    instructions: str | None = Field(default=None, sa_column=Column(Text))
    duration_minutes: int = Field(default=60)
    passing_score: Decimal = Field(default=60)
    shuffle_sections: bool = Field(default=False)
    anti_cheating_enabled: bool = Field(default=True)
    status: str = Field(default="draft", max_length=20)
    created_by_user_id: UUID | None = Field(
        default=None, foreign_key="organization_users.user_id"
    )
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    is_deleted: bool = Field(default=False)


class AssessmentSection(BaseModel, table=True):
    __tablename__ = "assessment_sections"
    __table_args__ = (
        UniqueConstraint(
            "assessment_id",
            "section_order",
            name="assessment_sections_assessment_id_section_order_key",
        ),
    )

    id: UUID = Field(
        default_factory=uuid4,
        alias="section_id",
        sa_column=Column("section_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    assessment_id: UUID = Field(foreign_key="assessments.assessment_id")
    section_order: int
    section_title: str | None = Field(default=None, max_length=255)
    question_type: str = Field(max_length=50)
    variants_to_select: int | None = Field(default=1)
    points_per_question: int | None = Field(default=10)
    selection_strategy: str | None = Field(default="random", max_length=50)
    created_at: datetime = Field(default_factory=datetime.utcnow)


class SectionQuestionPool(BaseModel, table=True):
    __tablename__ = "section_question_pool"

    id: UUID = Field(
        default_factory=uuid4,
        alias="pool_entry_id",
        sa_column=Column("pool_entry_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    section_id: UUID = Field(foreign_key="assessment_sections.section_id")
    question_id: UUID = Field(foreign_key="question_bank.question_id")
    variant_order: int | None = Field(default=None)
    is_active: bool | None = Field(default=True)
    difficulty_weight: Decimal | None = Field(
        default=Decimal("1.0"), max_digits=3, decimal_places=2
    )
    created_at: datetime = Field(default_factory=datetime.utcnow)


class OngoingAssessment(BaseModel, table=True):
    __tablename__ = "ongoing_assessments"

    id: UUID = Field(
        default_factory=uuid4,
        alias="session_id",
        sa_column=Column("session_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    assessment_id: UUID = Field(foreign_key="assessments.assessment_id")
    application_id: UUID = Field(foreign_key="candidate_applications.application_id")
    organization_id: UUID = Field(foreign_key="organizations.organization_id")
    assigned_questions: dict = Field(sa_column=Column(JSONB))
    status: str = Field(default="not_started", max_length=20)
    started_at: datetime | None = Field(default=None)
    submitted_at: datetime | None = Field(default=None)
    time_spent_seconds: int | None = Field(default=None)
    total_score: Decimal | None = Field(default=None)
    total_points: int | None = Field(default=None)
    max_points: int | None = Field(default=None)
    flag_count: int = Field(default=0)
    recording_url: str | None = Field(default=None, max_length=500)
    webcam_recording_url: str | None = Field(default=None, sa_column=Column(Text))
    screen_recording_compressed_url: str | None = Field(default=None, sa_column=Column(Text))
    webcam_recording_compressed_url: str | None = Field(default=None, sa_column=Column(Text))
    browser_info: dict | None = Field(default=None, sa_column=Column(JSONB))
    ip_address: str | None = Field(default=None, sa_column=Column(INET(), nullable=True))


class CandidateAssignedQuestion(BaseModel, table=True):
    __tablename__ = "candidate_assigned_questions"

    id: UUID = Field(
        default_factory=uuid4,
        alias="assignment_id",
        sa_column=Column("assignment_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    session_id: UUID = Field(foreign_key="ongoing_assessments.session_id")
    section_id: UUID
    pool_entry_id: UUID | None = Field(default=None)
    question_snapshot: dict = Field(sa_column=Column(JSONB))
    display_order: int
    assigned_at: datetime = Field(default_factory=datetime.utcnow)


class CandidateAnswer(BaseModel, table=True):
    __tablename__ = "candidate_answers"

    id: UUID = Field(
        default_factory=uuid4,
        alias="answer_id",
        sa_column=Column("answer_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    session_id: UUID = Field(foreign_key="ongoing_assessments.session_id")
    question_id: UUID = Field(foreign_key="question_bank.question_id")
    question_order: int
    answer_data: dict = Field(sa_column=Column(JSONB))
    is_correct: bool | None = Field(default=None)
    points_earned: Decimal | None = Field(default=None)
    points_max: int
    time_spent_seconds: int | None = Field(default=None)
    answered_at: datetime | None = Field(default=None)
    assignment_id: UUID | None = Field(
        default=None, foreign_key="candidate_assigned_questions.assignment_id"
    )


class StageOnboarding(BaseModel, table=True):
    __tablename__ = "stage_onboarding"

    id: UUID = Field(
        default_factory=uuid4,
        alias="onboarding_id",
        sa_column=Column("onboarding_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    application_id: UUID = Field(foreign_key="candidate_applications.application_id")
    stage_type: str = Field(max_length=30)
    session_id: UUID | None = Field(default=None)
    device_test_passed: bool = Field(default=False)
    camera_test_passed: bool = Field(default=False)
    microphone_test_passed: bool = Field(default=False)
    face_calibration_passed: bool = Field(default=False)
    face_embedding: bytes | None = Field(default=None, sa_column=Column(BYTEA))
    face_mesh_data: dict | None = Field(default=None, sa_column=Column(JSONB))
    voice_calibration_passed: bool = Field(default=False)
    instructions_accepted: bool = Field(default=False)
    completed_at: datetime | None = Field(default=None)
    created_at: datetime = Field(default_factory=datetime.utcnow)


# =============================================================================
# SECTION 7: AI INTERVIEW CONFIG & SESSIONS (4 Tables)
# =============================================================================


class AIInterviewConfig(SQLModel, table=True):
    """AI interview configuration - uses config_id as primary key."""

    __tablename__ = "ai_interview_configs"

    config_id: UUID = Field(default_factory=uuid4, primary_key=True)
    organization_id: UUID = Field(foreign_key="organizations.organization_id")
    position_id: UUID | None = Field(default=None, foreign_key="positions.position_id")
    title: str = Field(max_length=255)
    interview_type: str = Field(max_length=20)  # recorded, live_ai
    instructions: str | None = Field(default=None, sa_column=Column(Text))
    max_retakes: int = Field(default=1)
    think_time_seconds: int | None = Field(default=30)
    answer_time_seconds: int | None = Field(default=120)
    questions: dict = Field(sa_column=Column(JSONB))
    live_interview_context: str | None = Field(default=None, sa_column=Column(Text))
    difficulty: str | None = Field(default="Mid Level")
    total_duration_minutes: int | None = Field(default=30)
    show_ai_feedback: bool = Field(default=True)
    recording_required: bool = Field(default=True)
    live_flow_config: dict | None = Field(default=None, sa_column=Column(JSONB))
    created_by_user_id: UUID | None = Field(
        default=None, foreign_key="organization_users.user_id"
    )
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    is_deleted: bool = Field(default=False)


class OngoingInterview(SQLModel, table=True):
    """Ongoing interview session - uses session_id as primary key."""

    __tablename__ = "ongoing_interviews"

    session_id: UUID = Field(default_factory=uuid4, primary_key=True)
    config_id: UUID = Field(foreign_key="ai_interview_configs.config_id")
    application_id: UUID = Field(foreign_key="candidate_applications.application_id")
    organization_id: UUID = Field(foreign_key="organizations.organization_id")
    interview_type: str = Field(max_length=20)
    status: str = Field(default="not_started", max_length=20)
    started_at: datetime | None = Field(default=None)
    completed_at: datetime | None = Field(default=None)
    overall_score: Decimal | None = Field(default=None)
    technical_score: Decimal | None = Field(default=None)
    communication_score: Decimal | None = Field(default=None)
    confidence_score: Decimal | None = Field(default=None)
    ai_analysis: dict | None = Field(default=None, sa_column=Column(JSONB))
    ai_recommendation: str | None = Field(default=None, max_length=50)
    recording_url: str | None = Field(default=None, max_length=500)
    flag_count: int = Field(default=0)


class InterviewResponse(SQLModel, table=True):
    """Interview response - uses response_id as primary key."""

    __tablename__ = "interview_responses"

    response_id: UUID = Field(default_factory=uuid4, primary_key=True)
    session_id: UUID = Field(foreign_key="ongoing_interviews.session_id")
    question_id: str = Field(max_length=50)
    question_order: int
    question_text: str = Field(sa_column=Column(Text))
    video_url: str | None = Field(default=None, sa_column=Column(Text))
    audio_url: str | None = Field(default=None, max_length=500)
    transcript: str | None = Field(default=None, sa_column=Column(Text))
    transcript_confidence: Decimal | None = Field(default=None)
    retake_number: int = Field(default=1)
    duration_seconds: int | None = Field(default=None)
    ai_score: Decimal | None = Field(default=None)
    ai_feedback: dict | None = Field(default=None, sa_column=Column(JSONB))
    emotion_analysis: dict | None = Field(default=None, sa_column=Column(JSONB))
    # Candidate-assessment behavioral scores (trial_c model). Kept SEPARATE from
    # emotion_analysis, which is reserved for the anti-cheating emotion signal.
    behavioral_analysis: dict | None = Field(default=None, sa_column=Column(JSONB))
    answered_at: datetime | None = Field(default=None)
    processing_status: str = Field(default="pending", max_length=50)
    video_compressed_url: str | None = Field(default=None, sa_column=Column(Text))


class AIInterviewTurn(BaseModel, table=True):
    __tablename__ = "ai_interview_turns"

    id: UUID = Field(
        default_factory=uuid4,
        alias="turn_id",
        sa_column=Column("turn_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    session_id: UUID = Field(foreign_key="ongoing_interviews.session_id")
    turn_number: int
    speaker: str = Field(max_length=20)  # ai, candidate
    content: str | None = Field(default=None, sa_column=Column(Text))
    transcript: str | None = Field(default=None, sa_column=Column(Text))
    transcript_confidence: Decimal | None = Field(default=None)
    ai_model_used: str | None = Field(default=None, max_length=100)
    audio_url: str | None = Field(default=None, max_length=500)
    duration_seconds: int | None = Field(default=None)
    analysis: dict | None = Field(default=None, sa_column=Column(JSONB))
    emotion_analysis: dict | None = Field(default=None, sa_column=Column(JSONB))
    created_at: datetime = Field(default_factory=datetime.utcnow)


# =============================================================================
# SECTION 8: LIVE INTERVIEW (2 Tables)
# =============================================================================


class LiveInterviewConfig(BaseModel, table=True):
    __tablename__ = "live_interview_configs"

    id: UUID = Field(
        default_factory=uuid4,
        alias="config_id",
        sa_column=Column("config_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    organization_id: UUID = Field(foreign_key="organizations.organization_id")
    position_id: UUID | None = Field(default=None, foreign_key="positions.position_id")
    title: str = Field(max_length=255)
    interview_type: str | None = Field(default="technical", max_length=50)
    duration_minutes: int = Field(default=60)
    instructions: str | None = Field(default=None, sa_column=Column(Text))
    suggested_questions: dict | None = Field(default=None, sa_column=Column(JSONB))
    scoring_rubric: dict | None = Field(default=None, sa_column=Column(JSONB))
    created_at: datetime = Field(default_factory=datetime.utcnow)
    is_deleted: bool = Field(default=False)


class LiveInterviewSession(BaseModel, table=True):
    __tablename__ = "live_interview_sessions"

    id: UUID = Field(
        default_factory=uuid4,
        alias="session_id",
        sa_column=Column("session_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    config_id: UUID = Field(foreign_key="live_interview_configs.config_id")
    application_id: UUID = Field(foreign_key="candidate_applications.application_id")
    organization_id: UUID = Field(foreign_key="organizations.organization_id")
    interviewer_id: UUID | None = Field(
        default=None, foreign_key="organization_users.user_id"
    )
    scheduled_at: datetime | None = Field(default=None)
    meeting_link: str | None = Field(default=None, max_length=500)
    meeting_provider: str | None = Field(default=None, max_length=50)
    status: str = Field(default="scheduled", max_length=20)
    started_at: datetime | None = Field(default=None)
    ended_at: datetime | None = Field(default=None)
    recording_url: str | None = Field(default=None, max_length=500)
    transcript: str | None = Field(default=None, sa_column=Column(Text))
    ai_analysis: dict | None = Field(default=None, sa_column=Column(JSONB))
    interviewer_notes: str | None = Field(default=None, sa_column=Column(Text))
    interviewer_rating: Decimal | None = Field(default=None)
    interviewer_decision: str | None = Field(default=None, max_length=20)
    feedback_submitted_at: datetime | None = Field(default=None)


# =============================================================================
# SECTION 9: CV & GITHUB ANALYSIS (2 Tables)
# =============================================================================


class CVAnalysis(BaseModel, table=True):
    __tablename__ = "cv_analysis"

    id: UUID = Field(
        default_factory=uuid4,
        alias="analysis_id",
        sa_column=Column("analysis_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    application_id: UUID = Field(
        foreign_key="candidate_applications.application_id", unique=True
    )
    organization_id: UUID = Field(foreign_key="organizations.organization_id")
    cv_file_url: str | None = Field(default=None, max_length=500)
    parsed_data: dict | None = Field(default=None, sa_column=Column(JSONB))
    education: list | None = Field(default=None, sa_column=Column(JSONB))
    work_history: list | None = Field(default=None, sa_column=Column(JSONB))
    skill_gap_analysis: str | None = Field(default=None, sa_column=Column(Text))
    github_profile: dict | None = Field(default=None, sa_column=Column(JSONB))
    skills: list | None = Field(default=None, sa_column=Column(ARRAY(String)))
    experience_years: Decimal | None = Field(default=None)
    match_score: Decimal | None = Field(default=None)
    keyword_match_score: Decimal | None = Field(
        default=None
    )  # 0-100, computed from jd_keywords vs parsed_data
    profile_embedding: list | None = Field(default=None, sa_column=Column(JSONB))
    analyzed_at: datetime = Field(default_factory=datetime.utcnow)


class GitHubAnalysis(BaseModel, table=True):
    __tablename__ = "github_analysis"

    id: UUID = Field(
        default_factory=uuid4,
        alias="analysis_id",
        sa_column=Column("analysis_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    candidate_id: UUID = Field(
        foreign_key="candidate_profiles.candidate_id", unique=True
    )
    organization_id: UUID = Field(foreign_key="organizations.organization_id")
    github_url: str | None = Field(default=None, max_length=500)
    github_username: str | None = Field(default=None, max_length=100)
    top_languages: dict | None = Field(default=None, sa_column=Column(JSONB))
    repo_count: int | None = Field(default=None)
    total_stars: int | None = Field(default=None)
    total_forks: int | None = Field(default=None)
    contribution_score: Decimal | None = Field(default=None)
    code_quality_score: Decimal | None = Field(default=None)
    documentation_score: Decimal | None = Field(default=None)
    activity_score: Decimal | None = Field(default=None)
    analysis_data: dict | None = Field(default=None, sa_column=Column(JSONB))
    notable_repos: list | None = Field(default=None, sa_column=Column(JSONB))
    analyzed_at: datetime = Field(default_factory=datetime.utcnow)


# =============================================================================
# SECTION 10: INTEGRITY & PROCTORING (1 Table)
# =============================================================================


class ProctoringFlag(BaseModel, table=True):
    __tablename__ = "proctoring_flags"

    id: UUID = Field(
        default_factory=uuid4,
        alias="flag_id",
        sa_column=Column("flag_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    application_id: UUID = Field(foreign_key="candidate_applications.application_id")
    session_id: UUID
    session_type: str = Field(max_length=30)  # assessment, ai_interview
    organization_id: UUID = Field(foreign_key="organizations.organization_id")
    timestamp_seconds: int
    event_type: str = Field(max_length=50)
    severity: str = Field(max_length=10)  # high, medium, low
    evidence: str | None = Field(default=None, sa_column=Column(Text))
    detected_by: str | None = Field(default=None, max_length=50)
    confidence_score: Decimal | None = Field(default=None)
    screenshot_url: str | None = Field(default=None, max_length=500)
    time_display: str | None = Field(default=None, max_length=20)
    priority_weight: Decimal = Field(default=Decimal("0"), sa_column=Column(Numeric(5, 2), server_default="0"))
    status: str = Field(default="pending", max_length=20)
    reviewed_by_user_id: UUID | None = Field(
        default=None, foreign_key="organization_users.user_id"
    )
    reviewed_at: datetime | None = Field(default=None)
    review_notes: str | None = Field(default=None, sa_column=Column(Text))
    created_at: datetime = Field(default_factory=datetime.utcnow)


# =============================================================================
# SECTION 11: PIPELINE TRACKING (2 Tables)
# =============================================================================


class PipelineTransition(BaseModel, table=True):
    __tablename__ = "pipeline_transitions"

    id: UUID = Field(
        default_factory=uuid4,
        alias="transition_id",
        sa_column=Column("transition_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    application_id: UUID = Field(foreign_key="candidate_applications.application_id")
    organization_id: UUID = Field(foreign_key="organizations.organization_id")
    from_status: str | None = Field(default=None, max_length=30)
    to_status: str = Field(max_length=30)
    from_stage: str | None = Field(default=None, max_length=50)
    to_stage: str | None = Field(default=None, max_length=50)
    triggered_by_user_id: UUID | None = Field(
        default=None, foreign_key="organization_users.user_id"
    )
    trigger_type: str | None = Field(default="manual", max_length=20)
    reason: str | None = Field(default=None, sa_column=Column(Text))
    transition_metadata: dict | None = Field(default=None, sa_column=Column("metadata", JSONB))
    created_at: datetime = Field(default_factory=datetime.utcnow)


class RecruiterAssignmentLog(BaseModel, table=True):
    __tablename__ = "recruiter_assignment_logs"

    id: UUID = Field(
        default_factory=uuid4,
        alias="log_id",
        sa_column=Column("log_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    organization_id: UUID = Field(foreign_key="organizations.organization_id")
    position_id: UUID | None = Field(default=None, foreign_key="positions.position_id")
    group_id: UUID | None = Field(default=None, foreign_key="candidate_groups.group_id")
    user_id: UUID | None = Field(default=None, foreign_key="organization_users.user_id")
    action: str = Field(max_length=20)  # assigned, unassigned
    assigned_by_user_id: UUID | None = Field(
        default=None, foreign_key="organization_users.user_id"
    )
    created_at: datetime = Field(default_factory=datetime.utcnow)


# =============================================================================
# SECTION 12: OFFERS & HIRING (2 Tables)
# =============================================================================


class Offer(BaseModel, table=True):
    __tablename__ = "offers"

    id: UUID = Field(
        default_factory=uuid4,
        alias="offer_id",
        sa_column=Column("offer_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    application_id: UUID = Field(foreign_key="candidate_applications.application_id")
    organization_id: UUID = Field(foreign_key="organizations.organization_id")
    position_id: UUID = Field(foreign_key="positions.position_id")
    salary_offered: Decimal | None = Field(default=None)
    salary_currency: str | None = Field(default="USD", max_length=3)
    bonus_offered: Decimal | None = Field(default=None)
    equity_offered: str | None = Field(default=None, max_length=100)
    start_date: date | None = Field(default=None)
    offer_details: dict | None = Field(default=None, sa_column=Column(JSONB))
    offer_letter_url: str | None = Field(default=None, max_length=500)
    status: str = Field(default="pending", max_length=20)
    created_by_user_id: UUID | None = Field(
        default=None, foreign_key="organization_users.user_id"
    )
    offered_at: datetime = Field(default_factory=datetime.utcnow)
    expires_at: datetime | None = Field(default=None)
    responded_at: datetime | None = Field(default=None)
    decline_reason: str | None = Field(default=None, sa_column=Column(Text))


class Hire(BaseModel, table=True):
    __tablename__ = "hires"

    id: UUID = Field(
        default_factory=uuid4,
        alias="hire_id",
        sa_column=Column("hire_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    application_id: UUID = Field(
        foreign_key="candidate_applications.application_id", unique=True
    )
    organization_id: UUID = Field(foreign_key="organizations.organization_id")
    position_id: UUID = Field(foreign_key="positions.position_id")
    offer_id: UUID | None = Field(default=None, foreign_key="offers.offer_id")
    final_salary: Decimal | None = Field(default=None)
    salary_currency: str | None = Field(default="USD", max_length=3)
    start_date: date | None = Field(default=None)
    employee_id: str | None = Field(default=None, max_length=50)
    onboarding_status: str | None = Field(default="pending", max_length=20)
    hired_by_user_id: UUID | None = Field(
        default=None, foreign_key="organization_users.user_id"
    )
    hired_at: datetime = Field(default_factory=datetime.utcnow)


# =============================================================================
# SECTION 13: NOTIFICATIONS & LOGS (3 Tables)
# =============================================================================


class Notification(BaseModel, table=True):
    __tablename__ = "notifications"

    id: UUID = Field(
        default_factory=uuid4,
        alias="notification_id",
        sa_column=Column("notification_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    organization_id: UUID = Field(foreign_key="organizations.organization_id")
    recipient_user_id: UUID | None = Field(
        default=None, foreign_key="organization_users.user_id"
    )
    recipient_candidate_id: UUID | None = Field(
        default=None, foreign_key="candidate_profiles.candidate_id"
    )
    type: str = Field(max_length=50)
    title: str = Field(max_length=255)
    message: str | None = Field(default=None, sa_column=Column(Text))
    data: dict | None = Field(default=None, sa_column=Column(JSONB))
    action_url: str | None = Field(default=None, max_length=500)
    is_read: bool = Field(default=False)
    read_at: datetime | None = Field(default=None)
    created_at: datetime = Field(default_factory=datetime.utcnow)


class EmailLog(BaseModel, table=True):
    __tablename__ = "email_logs"

    id: UUID = Field(
        default_factory=uuid4,
        alias="email_id",
        sa_column=Column("email_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    organization_id: UUID = Field(foreign_key="organizations.organization_id")
    recipient_email: str = Field(max_length=255)
    recipient_name: str | None = Field(default=None, max_length=255)
    subject: str = Field(max_length=255)
    template_type: str | None = Field(default=None, max_length=50)
    template_data: dict | None = Field(default=None, sa_column=Column(JSONB))
    status: str | None = Field(default=None, max_length=20)
    provider_message_id: str | None = Field(default=None, max_length=255)
    error_message: str | None = Field(default=None, sa_column=Column(Text))
    sent_at: datetime | None = Field(default=None)
    created_at: datetime = Field(default_factory=datetime.utcnow)


class SystemLog(BaseModel, table=True):
    __tablename__ = "system_logs"

    id: UUID = Field(
        default_factory=uuid4,
        alias="log_id",
        sa_column=Column("log_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    organization_id: UUID | None = Field(
        default=None, foreign_key="organizations.organization_id"
    )
    user_id: UUID | None = Field(default=None, foreign_key="organization_users.user_id")
    candidate_id: UUID | None = Field(
        default=None, foreign_key="candidate_profiles.candidate_id"
    )
    action: str = Field(max_length=100)
    entity_type: str | None = Field(default=None, max_length=50)
    entity_id: UUID | None = Field(default=None)
    details: dict | None = Field(default=None, sa_column=Column(JSONB))
    ip_address: str | None = Field(default=None, sa_column=Column(INET(), nullable=True))
    user_agent: str | None = Field(default=None, sa_column=Column(Text))
    created_at: datetime = Field(default_factory=datetime.utcnow)


# =============================================================================
# SECTION 14: APPROVAL REQUESTS (1 Table)
# =============================================================================


class ApprovalRequest(BaseModel, table=True):
    __tablename__ = "approval_requests"

    id: UUID = Field(
        default_factory=uuid4,
        alias="request_id",
        sa_column=Column("request_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    organization_id: UUID = Field(foreign_key="organizations.organization_id")
    requester_id: UUID = Field()
    request_type: str = Field(max_length=20)  # project, position
    entity_id: UUID | None = Field(
        default=None
    )  # the ID of the project/position being approved
    data: dict = Field(sa_column=Column(JSONB))  # creation payload
    status: str = Field(default="pending", max_length=20)  # pending, approved, rejected
    reviewer_id: UUID | None = Field(default=None)
    assigned_tech_id: UUID | None = Field(default=None)
    review_notes: str | None = Field(default=None, sa_column=Column(Text))
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


# =============================================================================
# SECTION 15: LIVE INTERVIEW V2 — AI-POWERED (4 Tables)
# =============================================================================


class LiV2Rubric(BaseModel, table=True):
    """Live Interview V2 rubric — defines competency dimensions with behavioral anchors."""

    __tablename__ = "li_v2_rubrics"

    id: UUID = Field(
        default_factory=uuid4,
        alias="rubric_id",
        sa_column=Column("rubric_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    group_id: UUID = Field(foreign_key="candidate_groups.group_id")
    organization_id: UUID = Field(foreign_key="organizations.organization_id")
    version: int = Field(default=1)
    dimensions: list = Field(default_factory=list, sa_column=Column(JSONB))
    # dimensions: [{dimension_id, name, weight, anchors: {substandard, proficient, excellent}}]
    state: str = Field(default="draft", max_length=20)  # draft | frozen
    time_budget_minutes: int = Field(default=30)
    language: str = Field(default="en", max_length=5)  # en | ar (arabic support future)
    include_weak_topics: bool = Field(
        default=False
    )  # inject candidate's weak assessment topics into agent context
    created_at: datetime = Field(default_factory=datetime.utcnow)
    frozen_at: datetime | None = Field(default=None)
    updated_at: datetime | None = Field(default=None)
    created_by_user_id: UUID | None = Field(
        default=None, foreign_key="organization_users.user_id"
    )


class LiV2Bank(BaseModel, table=True):
    """Live Interview V2 question bank — approved questions with per-question rubrics."""

    __tablename__ = "li_v2_banks"

    id: UUID = Field(
        default_factory=uuid4,
        alias="bank_id",
        sa_column=Column("bank_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    rubric_id: UUID = Field(foreign_key="li_v2_rubrics.rubric_id")
    group_id: UUID = Field(foreign_key="candidate_groups.group_id")
    organization_id: UUID = Field(foreign_key="organizations.organization_id")
    version: int = Field(default=1)
    items: list = Field(default_factory=list, sa_column=Column(JSONB))
    # items: [{bank_item_id, text, primary_dimension_id, secondary_dimension_ids, difficulty,
    #          is_mandatory, is_approved, estimated_duration_seconds, question_rubric: {sub_criteria: [...]}}]
    state: str = Field(default="draft", max_length=20)  # draft | frozen
    created_at: datetime = Field(default_factory=datetime.utcnow)
    frozen_at: datetime | None = Field(default=None)
    updated_at: datetime | None = Field(default=None)
    created_by_user_id: UUID | None = Field(
        default=None, foreign_key="organization_users.user_id"
    )


class LiV2Session(BaseModel, table=True):
    """Live Interview V2 session — one candidate interview with the AI agent."""

    __tablename__ = "li_v2_sessions"

    id: UUID = Field(
        default_factory=uuid4,
        alias="session_id",
        sa_column=Column("session_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    candidate_id: UUID = Field(foreign_key="candidate_profiles.candidate_id")
    application_id: UUID = Field(foreign_key="candidate_applications.application_id")
    group_id: UUID = Field(foreign_key="candidate_groups.group_id")
    organization_id: UUID = Field(foreign_key="organizations.organization_id")
    rubric_id: UUID = Field(foreign_key="li_v2_rubrics.rubric_id")
    bank_id: UUID = Field(foreign_key="li_v2_banks.bank_id")
    room_name: str | None = Field(default=None, max_length=255)
    state: str = Field(default="pending", max_length=20)
    # pending | in_progress | completed | failed | cancelled
    # utc, empty means the candidate can join at any time
    scheduled_at: datetime | None = Field(default=None)
    time_zone: str | None = Field(default=None, max_length=64)
    planned_minutes: int | None = Field(default=None)
    meeting_link: str | None = Field(default=None, max_length=500)
    started_at: datetime | None = Field(default=None)
    ended_at: datetime | None = Field(default=None)
    duration_seconds: int | None = Field(default=None)
    context_pool: dict | None = Field(default=None, sa_column=Column(JSONB))
    transcript: list | None = Field(default=None, sa_column=Column(JSONB))
    # transcript: [{role, text, pillar_idx, phase, timestamp}] — saved by agent on shutdown
    recording_url: str | None = Field(default=None, max_length=500)
    webcam_recording_url: str | None = Field(default=None, sa_column=Column(Text))
    screen_recording_compressed_url: str | None = Field(default=None, sa_column=Column(Text))
    webcam_recording_compressed_url: str | None = Field(default=None, sa_column=Column(Text))
    created_at: datetime = Field(default_factory=datetime.utcnow)


class LiV2Evaluation(BaseModel, table=True):
    """Live Interview V2 evaluation — judge pipeline results for a session."""

    __tablename__ = "li_v2_evaluations"

    id: UUID = Field(
        default_factory=uuid4,
        alias="evaluation_id",
        sa_column=Column("evaluation_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    session_id: UUID = Field(foreign_key="li_v2_sessions.session_id")
    organization_id: UUID = Field(foreign_key="organizations.organization_id")
    overall_score: Decimal | None = Field(default=None)  # 0.0 to 1.0
    overall_score_pct: int | None = Field(default=None)  # 0 to 100
    auto_verdict: str | None = Field(default=None, max_length=20)
    # strong_pass | pass | borderline | fail
    meets_criteria: bool | None = Field(default=None)
    coverage_ratio: Decimal | None = Field(
        default=None
    )  # fraction of dimensions covered
    per_question_results: dict | None = Field(default=None, sa_column=Column(JSONB))
    dimension_scores: dict | None = Field(default=None, sa_column=Column(JSONB))
    auto_tags: dict | None = Field(default=None, sa_column=Column(JSONB))
    # strong_on, weak_on, cv_verified, etc.
    integrity_flags: dict | None = Field(default=None, sa_column=Column(JSONB))
    # injection attempts, anomalies
    evaluation_confidence: str | None = Field(default=None, max_length=10)
    # high | medium | low
    judge_model: str | None = Field(default=None, max_length=100)
    judged_at: datetime | None = Field(default=None)


# =============================================================================
# SECTION 16: CV INGESTION PIPELINE (2 Tables)
# =============================================================================


class CVIngestionJob(SQLModel, table=True):
    """
    Tracks a CV ingestion job (from ZIP upload or Google Drive sync).
    Lifecycle: pending → processing → completed | failed
    """

    __tablename__ = "cv_ingestion_jobs"

    id: UUID = Field(
        default_factory=uuid4,
        alias="job_id",
        sa_column=Column("job_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    organization_id: UUID = Field(foreign_key="organizations.organization_id")
    position_id: UUID = Field(foreign_key="positions.position_id")
    created_by_user_id: UUID | None = Field(
        default=None, foreign_key="organization_users.user_id"
    )

    # Status lifecycle
    status: str = Field(
        default="pending", max_length=20
    )  # pending|processing|completed|failed
    source_type: str = Field(max_length=20)  # zip_upload | google_drive
    source_filename: str | None = Field(default=None, max_length=255)

    # Progress counters
    total_files: int = Field(default=0)
    processed_files: int = Field(default=0)
    skipped_files: int = Field(default=0)

    # Error and log
    error_message: str | None = Field(default=None, sa_column=Column(Text))
    processing_log: list | None = Field(default=None, sa_column=Column(JSONB))

    created_at: datetime = Field(default_factory=datetime.utcnow)
    completed_at: datetime | None = Field(default=None)


class DriveIngestionSchedule(SQLModel, table=True):
    """
    Tracks a recurring or one-time Google Drive folder sync schedule.
    Uses Celery ETA self-chaining: schedule dispatches a task at start_date,
    which re-enqueues itself at next_run_at after completion.
    """

    __tablename__ = "drive_ingestion_schedules"

    id: UUID = Field(
        default_factory=uuid4,
        alias="schedule_id",
        sa_column=Column("schedule_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    organization_id: UUID = Field(foreign_key="organizations.organization_id")
    position_id: UUID = Field(foreign_key="positions.position_id")
    created_by_user_id: UUID | None = Field(
        default=None, foreign_key="organization_users.user_id"
    )

    # Google Drive config
    drive_folder_id: str = Field(max_length=255)
    drive_folder_url: str | None = Field(default=None, max_length=500)

    # Frequency: both 0 = one-time run
    frequency_days: int = Field(default=0)
    frequency_hours: int = Field(default=0)

    # Scheduling
    start_date: datetime = Field(default_factory=datetime.utcnow)
    next_run_at: datetime | None = Field(default=None)
    last_run_at: datetime | None = Field(default=None)
    last_job_id: UUID | None = Field(default=None)

    # Celery task tracking (for revocation)
    celery_task_id: str | None = Field(default=None, max_length=255)

    is_active: bool = Field(default=True)
    created_at: datetime = Field(default_factory=datetime.utcnow)


# =============================================================================
# TYPE ALIASES FOR BACKWARD COMPATIBILITY
# =============================================================================

# Alias for OrganizationUser to maintain compatibility with existing code
User = OrganizationUser


class LoginAttempt(SQLModel, table=True):
    """One password attempt that has not succeeded."""

    __tablename__ = "login_attempts"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    kind: str = Field(max_length=20)
    name: str = Field(max_length=255, index=True)
    ip: str = Field(default="", max_length=64)
    created_at: datetime = Field(default_factory=datetime.utcnow)


class AISetting(SQLModel, table=True):
    """One section of an organization's AI settings. Keys are never stored."""

    __tablename__ = "ai_settings"

    organization_id: UUID = Field(foreign_key="organizations.organization_id", primary_key=True)
    key: str = Field(primary_key=True, max_length=30)
    value: dict = Field(sa_column=Column(JSONB, nullable=False))
    updated_by: UUID = Field(foreign_key="organization_users.user_id")
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class AISettingChange(SQLModel, table=True):
    """All settings before and after one change."""

    __tablename__ = "ai_settings_history"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    organization_id: UUID = Field(foreign_key="organizations.organization_id", index=True)
    action: str = Field(max_length=20)  # apply, rollback
    before: dict = Field(sa_column=Column(JSONB, nullable=False))
    after: dict = Field(sa_column=Column(JSONB, nullable=False))
    updated_by: UUID = Field(foreign_key="organization_users.user_id")
    updated_at: datetime = Field(default_factory=datetime.utcnow)


# =============================================================================
# MCP: personal access tokens, pending actions, activity
# =============================================================================


class ApiToken(SQLModel, table=True):
    __tablename__ = "api_tokens"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    organization_id: UUID = Field(foreign_key="organizations.organization_id")
    # no foreign key: the organization admin login is not a row in organization_users
    user_id: UUID = Field(index=True)
    name: str = Field(max_length=100)
    token_hash: str = Field(max_length=64, unique=True)
    scope: str = Field(max_length=10)  # read, decide
    expires_at: datetime
    revoked_at: datetime | None = Field(default=None)
    last_used_at: datetime | None = Field(default=None)
    created_at: datetime = Field(default_factory=datetime.utcnow)


class McpPendingAction(SQLModel, table=True):
    """something an assistant prepared that the person has to confirm in the portal"""

    __tablename__ = "mcp_pending_actions"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    organization_id: UUID = Field(foreign_key="organizations.organization_id")
    user_id: UUID = Field(index=True)
    kind: str = Field(max_length=20)  # note, decision
    payload: dict = Field(default_factory=dict, sa_column=Column(JSONB))
    status: str = Field(default="pending", max_length=20)  # pending, confirmed, discarded
    created_at: datetime = Field(default_factory=datetime.utcnow)
    resolved_at: datetime | None = Field(default=None)


class McpActivity(SQLModel, table=True):
    __tablename__ = "mcp_activity_log"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    organization_id: UUID = Field(foreign_key="organizations.organization_id")
    user_id: UUID = Field(index=True)
    token_id: UUID = Field(foreign_key="api_tokens.id")
    tool: str = Field(max_length=60)
    created_at: datetime = Field(default_factory=datetime.utcnow)


class GradingCheckSet(SQLModel, table=True):
    """yes/no checks a recruiter approves before ai may grade a question."""

    __tablename__ = "grading_check_sets"
    __table_args__ = (
        UniqueConstraint("organization_id", "question_hash", "version", name="uq_grading_check_version"),
    )

    check_set_id: UUID = Field(default_factory=uuid4, primary_key=True)
    organization_id: UUID = Field(foreign_key="organizations.organization_id", index=True)
    question_hash: str = Field(max_length=64)
    question_text: str = Field(sa_column=Column(Text, nullable=False))
    version: int
    status: str = Field(default="draft", max_length=20)  # draft | approved
    checks: list = Field(sa_column=Column(JSONB, nullable=False))
    model: str | None = Field(default=None, max_length=200)
    prompt_version: str | None = Field(default=None, max_length=50)
    created_by_user_id: UUID | None = Field(default=None, foreign_key="organization_users.user_id")
    approved_by_user_id: UUID | None = Field(default=None, foreign_key="organization_users.user_id")
    approved_at: datetime | None = Field(default=None)
    created_at: datetime = Field(default_factory=datetime.utcnow)


class ApplicationEvent(SQLModel, table=True):
    """One row per change to a result, decision or offer. Never updated."""

    __tablename__ = "application_events"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    organization_id: UUID = Field(foreign_key="organizations.organization_id", index=True)
    application_id: UUID = Field(
        foreign_key="candidate_applications.application_id", index=True
    )
    stage_id: UUID | None = Field(default=None, foreign_key="group_pipeline_stages.stage_id")
    type: str = Field(max_length=40)
    from_value: str | None = Field(default=None, sa_column=Column(Text))
    to_value: str | None = Field(default=None, sa_column=Column(Text))
    reason: str | None = Field(default=None, sa_column=Column(Text))
    actor_id: UUID | None = Field(default=None, foreign_key="organization_users.user_id")
    actor_type: str = Field(default="system", max_length=10)  # person, system, ai
    created_at: datetime = Field(default_factory=datetime.utcnow)


# =============================================================================
# CONSENT AND RETENTION
# =============================================================================

class ConsentRecord(SQLModel, table=True):
    __tablename__ = "consent_records"

    consent_id: UUID = Field(default_factory=uuid4, primary_key=True)
    candidate_id: UUID = Field(foreign_key="candidate_profiles.candidate_id", index=True)
    organization_id: UUID = Field(foreign_key="organizations.organization_id")
    version: str = Field(max_length=30)
    accepted_at: datetime = Field(default_factory=datetime.utcnow)


class RetentionPolicy(SQLModel, table=True):
    __tablename__ = "retention_policies"

    organization_id: UUID = Field(foreign_key="organizations.organization_id", primary_key=True)
    days: int
    enabled: bool = Field(default=False)
    updated_by: UUID | None = Field(default=None, foreign_key="organization_users.user_id")
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class QuestionBankVersion(SQLModel, table=True):
    """a question as it was before an edit or regenerate."""

    __tablename__ = "question_bank_versions"

    id: UUID = Field(
        default_factory=uuid4,
        sa_column=Column("version_id", PG_UUID(as_uuid=True), primary_key=True),
    )
    question_id: UUID = Field(foreign_key="question_bank.question_id", index=True)
    version: int
    snapshot: dict = Field(sa_column=Column(JSONB, nullable=False))
    created_by_user_id: UUID | None = Field(default=None, foreign_key="organization_users.user_id")
    created_at: datetime = Field(default_factory=datetime.utcnow)
