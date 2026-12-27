"""separate grading, human score and decision

Revision ID: 0003_candidate_results
Revises: 0002

Safe to repeat, like 0002.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003_candidate_results"
down_revision = "0002"
branch_labels = None
depends_on = None

TABLE = "candidate_pipeline_progress"


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '5s'")
    for column in (
        sa.Column("grading_status", sa.String(20), nullable=False, server_default="not_started"),
        sa.Column("ai_score", sa.Numeric()),
        sa.Column("human_score", sa.Numeric()),
        sa.Column("human_score_reason", sa.Text()),
        sa.Column("human_score_by", sa.Uuid(), sa.ForeignKey("organization_users.user_id")),
        sa.Column("human_score_at", sa.DateTime()),
        sa.Column("pass_mark", sa.Numeric()),
        sa.Column("grading_error", sa.Text()),
        sa.Column("grading_meta", postgresql.JSONB()),
        sa.Column("decision", sa.String(20), nullable=False, server_default="undecided"),
        sa.Column("decision_reason", sa.Text()),
        sa.Column("decision_by", sa.Uuid(), sa.ForeignKey("organization_users.user_id")),
        sa.Column("decision_at", sa.DateTime()),
        sa.Column("decision_sent_at", sa.DateTime()),
        sa.Column("result_origin", sa.String(10)),
        sa.Column("extended_until", sa.DateTime()),
    ):
        op.add_column(TABLE, column, if_not_exists=True)

    op.create_table(
        "application_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.organization_id"), nullable=False),
        sa.Column(
            "application_id", sa.Uuid(), sa.ForeignKey("candidate_applications.application_id"), nullable=False
        ),
        sa.Column("stage_id", sa.Uuid(), sa.ForeignKey("group_pipeline_stages.stage_id")),
        sa.Column("type", sa.String(40), nullable=False),
        sa.Column("from_value", sa.Text()),
        sa.Column("to_value", sa.Text()),
        sa.Column("reason", sa.Text()),
        sa.Column("actor_id", sa.Uuid(), sa.ForeignKey("organization_users.user_id")),
        sa.Column("actor_type", sa.String(10), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        if_not_exists=True,
    )
    op.create_index("ix_application_events_organization_id", "application_events", ["organization_id"], if_not_exists=True)
    op.create_index("ix_application_events_application_id", "application_events", ["application_id"], if_not_exists=True)

    # old scores are kept, but nobody can tell who set them
    op.execute(
        f"""
        UPDATE {TABLE} SET
            ai_score = score,
            result_origin = CASE WHEN score IS NOT NULL OR passed IS NOT NULL THEN 'unknown' END,
            grading_status = CASE
                WHEN score IS NOT NULL THEN 'graded'
                WHEN status = 'in_progress' THEN 'in_progress'
                WHEN status IN ('completed', 'failed') AND passed IS FALSE AND session_id IS NULL THEN 'not_completed'
                WHEN status IN ('completed', 'failed') THEN 'needs_review'
                ELSE 'not_started'
            END
        """
    )
    # a next stage row was only ever created by moving the candidate on
    op.execute(
        f"""
        UPDATE {TABLE} p SET decision = 'advanced'
        FROM group_pipeline_stages s
        WHERE s.stage_id = p.stage_id AND EXISTS (
            SELECT 1 FROM {TABLE} later
            JOIN group_pipeline_stages ls ON ls.stage_id = later.stage_id
            WHERE later.application_id = p.application_id
              AND ls.group_id = s.group_id AND ls.stage_order > s.stage_order
        )
        """
    )
    # rejected and held people keep that decision on the last stage they reached
    op.execute(
        f"""
        UPDATE {TABLE} p SET decision = CASE a.status
            WHEN 'rejected' THEN 'rejected' WHEN 'holded' THEN 'held' ELSE 'advanced' END
        FROM candidate_applications a
        WHERE a.application_id = p.application_id AND p.decision = 'undecided'
          AND a.status IN ('rejected', 'holded', 'offered', 'hired')
        """
    )


def downgrade() -> None:
    op.drop_table("application_events")
    for name in (
        "grading_status", "ai_score", "human_score", "human_score_reason", "human_score_by",
        "human_score_at", "pass_mark", "grading_error", "grading_meta", "decision", "decision_reason",
        "decision_by", "decision_at", "decision_sent_at", "result_origin", "extended_until",
    ):
        op.drop_column(TABLE, name)
