"""allow notes, imports and logs made by the organization admin

The admin has no row in organization_users, so these columns stay empty for them.

Revision ID: 0009
Revises: 0008
"""
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

COLUMNS = (
    ("recruiter_notes", "author_id"),
    ("recruiter_assignment_logs", "user_id"),
    ("question_import_jobs", "created_by_user_id"),
    ("github_analysis_jobs", "created_by_user_id"),
)


def upgrade() -> None:
    for table, column in COLUMNS:
        op.alter_column(table, column, nullable=True)


def downgrade() -> None:
    for table, column in COLUMNS:
        op.execute(f"DELETE FROM {table} WHERE {column} IS NULL")
        op.alter_column(table, column, nullable=False)
