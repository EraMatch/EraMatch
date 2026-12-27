"""personal access tokens, pending actions and activity for the mcp server

Revision ID: 0008_mcp_tokens
Revises: 0002
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0008_mcp_tokens"
down_revision = "0002"
branch_labels = None
depends_on = None


def _uuid(name, *args, **kwargs):
    return sa.Column(name, sa.Uuid(), *args, nullable=False, **kwargs)


def _org():
    return sa.ForeignKeyConstraint(["organization_id"], ["organizations.organization_id"])


def upgrade() -> None:
    # safe to repeat: adopted databases may already have these tables
    op.create_table(
        "api_tokens",
        _uuid("id"),
        _uuid("organization_id"),
        _uuid("user_id"),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("scope", sa.String(10), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
        sa.Column("last_used_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        _org(),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash"),
        if_not_exists=True,
    )
    op.create_index("ix_api_tokens_user_id", "api_tokens", ["user_id"], if_not_exists=True)
    op.create_table(
        "mcp_pending_actions",
        _uuid("id"),
        _uuid("organization_id"),
        _uuid("user_id"),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("resolved_at", sa.DateTime(), nullable=True),
        _org(),
        sa.PrimaryKeyConstraint("id"),
        if_not_exists=True,
    )
    op.create_index("ix_mcp_pending_actions_user_id", "mcp_pending_actions", ["user_id"], if_not_exists=True)
    op.create_table(
        "mcp_activity_log",
        _uuid("id"),
        _uuid("organization_id"),
        _uuid("user_id"),
        _uuid("token_id"),
        sa.Column("tool", sa.String(60), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        _org(),
        sa.ForeignKeyConstraint(["token_id"], ["api_tokens.id"]),
        sa.PrimaryKeyConstraint("id"),
        if_not_exists=True,
    )
    op.create_index("ix_mcp_activity_log_user_id", "mcp_activity_log", ["user_id"], if_not_exists=True)


def downgrade() -> None:
    op.drop_table("mcp_activity_log")
    op.drop_table("mcp_pending_actions")
    op.drop_table("api_tokens")
