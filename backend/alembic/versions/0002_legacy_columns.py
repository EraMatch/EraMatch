"""columns that older databases may be missing

These used to be added at app startup. New databases already have them from the
baseline, so every step here is safe to repeat.

Revision ID: 0002
Revises: 0001
"""
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

COLUMNS = [
    ("cv_analysis", "github_profile", "JSONB"),
    ("cv_analysis", "profile_embedding", "JSONB"),
    ("positions", "jd_hdeval_qag", "JSONB"),
    ("positions", "jd_embedding", "JSONB"),
    ("li_v2_rubrics", "updated_at", "TIMESTAMP"),
    ("li_v2_rubrics", "created_by_user_id", "UUID"),
    ("li_v2_banks", "updated_at", "TIMESTAMP"),
    ("li_v2_banks", "created_by_user_id", "UUID"),
    ("li_v2_evaluations", "judge_model", "VARCHAR(100)"),
    ("projects", "created_by_user_id", "UUID"),
    ("candidate_groups", "created_by_user_id", "UUID"),
    ("question_bank", "created_by_user_id", "UUID"),
    ("assessments", "created_by_user_id", "UUID"),
    ("candidate_answers", "assignment_id", "UUID"),
    ("ai_interview_configs", "created_by_user_id", "UUID"),
    ("interview_responses", "behavioral_analysis", "JSONB"),
]


def upgrade() -> None:
    # Fail quickly instead of blocking the running app behind a long lock.
    op.execute("SET LOCAL lock_timeout = '5s'")
    for table, column, column_type in COLUMNS:
        op.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} {column_type}")

    # Candidates created before username login still need a username.
    op.execute(
        "UPDATE candidate_profiles "
        "SET username = LOWER(SUBSTRING(MD5(RANDOM()::TEXT || candidate_id::TEXT), 1, 10)) "
        "WHERE username IS NULL"
    )


def downgrade() -> None:
    # The baseline contains these columns, so there is nothing to undo.
    pass
