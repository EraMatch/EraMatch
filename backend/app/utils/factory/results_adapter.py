"""the only place that writes result columns.

they belong to the results service; until its migration is in, whatever is missing is skipped.
"""

from sqlalchemy import MetaData, Table, inspect, update

PROGRESS = "candidate_pipeline_progress"
EVENTS = "application_events"
RESULT_COLUMNS = (
    "grading_status", "ai_score", "human_score", "human_score_reason", "human_score_by", "human_score_at",
    "pass_mark", "grading_error", "grading_meta", "decision", "decision_reason", "decision_by",
    "decision_at", "decision_sent_at", "result_origin",
)


def write(conn, ds) -> dict:
    """returns what was written so the caller can say what was skipped."""
    inspector = inspect(conn)
    present = {c["name"] for c in inspector.get_columns(PROGRESS)} & set(RESULT_COLUMNS)
    if present:
        table = Table(PROGRESS, MetaData(), autoload_with=conn)
        for progress_id, values in ds.results.items():
            conn.execute(update(table).where(table.c.progress_id == progress_id)
                         .values({k: v for k, v in values.items() if k in present}))
    events = 0
    if ds.events and inspector.has_table(EVENTS):
        table = Table(EVENTS, MetaData(), autoload_with=conn)
        columns = set(table.columns.keys())
        conn.execute(table.insert(), [{k: v for k, v in e.items() if k in columns} for e in ds.events])
        events = len(ds.events)
    return {"result_columns": sorted(present), "events": events}
