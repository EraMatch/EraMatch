"""login attempts, ai settings and the technical admin permission

Revision ID: 0003
Revises: 0002
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql
from sqlmodel.sql.sqltypes import AutoString

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # safe to repeat: an adopted database may already have some of these
    existing = set(sa.inspect(op.get_bind()).get_table_names())
    op.execute(
        "ALTER TABLE user_permissions "
        "ADD COLUMN IF NOT EXISTS technical_admin BOOLEAN NOT NULL DEFAULT false"
    )
    if "login_attempts" not in existing:
        _login_attempts()
    if "ai_settings" not in existing:
        _ai_settings()
    if "ai_settings_history" not in existing:
        _ai_settings_history()


def _login_attempts() -> None:
    op.create_table(
        "login_attempts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("kind", AutoString(length=20), nullable=False),
        sa.Column("name", AutoString(length=255), nullable=False),
        sa.Column("ip", AutoString(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_login_attempts_name", "login_attempts", ["name"])


def _ai_settings() -> None:
    op.create_table(
        "ai_settings",
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.organization_id"), primary_key=True),
        sa.Column("key", AutoString(length=30), primary_key=True),
        sa.Column("value", postgresql.JSONB(), nullable=False),
        sa.Column("updated_by", sa.Uuid(), sa.ForeignKey("organization_users.user_id"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )


def _ai_settings_history() -> None:
    op.create_table(
        "ai_settings_history",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.organization_id"), nullable=False),
        sa.Column("action", AutoString(length=20), nullable=False),
        sa.Column("before", postgresql.JSONB(), nullable=False),
        sa.Column("after", postgresql.JSONB(), nullable=False),
        sa.Column("updated_by", sa.Uuid(), sa.ForeignKey("organization_users.user_id"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_ai_settings_history_organization_id", "ai_settings_history", ["organization_id"])


def downgrade() -> None:
    op.drop_table("ai_settings_history")
    op.drop_table("ai_settings")
    op.drop_table("login_attempts")
    op.drop_column("user_permissions", "technical_admin")
