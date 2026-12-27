"""approved grading checks per question, with versions

Revision ID: 0005_grading_checks
Revises: 0002
"""
import sqlalchemy as sa
import sqlmodel
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005_grading_checks"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '5s'")
    # adopted databases may already have it
    if sa.inspect(op.get_bind()).has_table("grading_check_sets"):
        return
    op.create_table(
        "grading_check_sets",
        sa.Column("check_set_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("question_hash", sqlmodel.sql.sqltypes.AutoString(length=64), nullable=False),
        sa.Column("question_text", sa.Text(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("status", sqlmodel.sql.sqltypes.AutoString(length=20), nullable=False),
        sa.Column("checks", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("model", sqlmodel.sql.sqltypes.AutoString(length=200), nullable=True),
        sa.Column("prompt_version", sqlmodel.sql.sqltypes.AutoString(length=50), nullable=True),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("approved_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("approved_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.organization_id"]),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["organization_users.user_id"]),
        sa.ForeignKeyConstraint(["approved_by_user_id"], ["organization_users.user_id"]),
        sa.PrimaryKeyConstraint("check_set_id"),
        sa.UniqueConstraint("organization_id", "question_hash", "version", name="uq_grading_check_version"),
    )
    op.create_index("ix_grading_check_sets_organization_id", "grading_check_sets", ["organization_id"])


def downgrade() -> None:
    op.drop_table("grading_check_sets")
