"""when and where a live interview takes place

Revision ID: 0010
Revises: 0009
"""
import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

COLUMNS = (
    ("scheduled_at", sa.DateTime()),
    ("time_zone", sa.String(64)),
    ("planned_minutes", sa.Integer()),
    ("meeting_link", sa.String(500)),
)


def upgrade() -> None:
    for name, kind in COLUMNS:
        op.add_column("li_v2_sessions", sa.Column(name, kind, nullable=True), if_not_exists=True)


def downgrade() -> None:
    for name, _ in COLUMNS:
        op.drop_column("li_v2_sessions", name)
