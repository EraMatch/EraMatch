"""consent records and retention policies

Revision ID: 0006_consent
Revises: 0002
"""
from alembic import op
from sqlmodel import SQLModel

import app.models  # noqa: F401

revision = "0006_consent"
down_revision = "0002"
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
