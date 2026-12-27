"""question bank approval states and versions

Questions that already exist are marked approved.

Revision ID: 0007_question_bank
Revises: 0002
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0007_question_bank"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("question_bank", sa.Column("status", sa.String(10), nullable=False, server_default="approved"))
    op.add_column("question_bank", sa.Column("checks", postgresql.JSONB(), nullable=True))
    op.add_column("question_bank", sa.Column("version", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("question_bank", sa.Column("approved_by_user_id", sa.Uuid(), nullable=True))
    op.add_column("question_bank", sa.Column("approved_at", sa.DateTime(), nullable=True))
    op.create_foreign_key(
        "question_bank_approved_by_user_id_fkey",
        "question_bank",
        "organization_users",
        ["approved_by_user_id"],
        ["user_id"],
    )
    op.create_table(
        "question_bank_versions",
        sa.Column("version_id", sa.Uuid(), primary_key=True),
        sa.Column("question_id", sa.Uuid(), sa.ForeignKey("question_bank.question_id"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("snapshot", postgresql.JSONB(), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(), sa.ForeignKey("organization_users.user_id"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index(
        "ix_question_bank_versions_question_id", "question_bank_versions", ["question_id"]
    )


def downgrade() -> None:
    op.drop_table("question_bank_versions")
    op.drop_constraint("question_bank_approved_by_user_id_fkey", "question_bank", type_="foreignkey")
    for name in ("approved_at", "approved_by_user_id", "version", "checks", "status"):
        op.drop_column("question_bank", name)
