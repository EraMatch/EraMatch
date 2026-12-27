"""consent records and retention policies

Revision ID: 0007
Revises: 0006
"""
from alembic import op
from sqlmodel import SQLModel

import app.models  # noqa: F401

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

TABLES = ["consent_records", "retention_policies"]


def upgrade() -> None:
    bind = op.get_bind()
    for name in TABLES:
        SQLModel.metadata.tables[name].create(bind, checkfirst=True)


def downgrade() -> None:
    for name in reversed(TABLES):
        op.drop_table(name)
