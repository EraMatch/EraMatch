"""
Video processing tasks for AI interview responses.

Flow:
1. Receive video URL and response details
2. Call AI service for transcription (Whisper)
3. Grade the transcript against the approved checks
4. Update database with results
5. Log to debug file for developer monitoring
"""
import asyncio
import json
import httpx
from datetime import datetime
from pathlib import Path
from uuid import UUID

from worker.celery_app import celery_app
from app.core.ai_service import ai_service_headers
from app.core.config import settings
from app.services.grading import interview as interview_grading


AI_SERVICE_URL = settings.AI_SERVICE_URL

# Debug log file for developer monitoring
DEBUG_LOG_PATH = Path("logs/video_processing_debug.json")
DEBUG_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)


def _get_db_conn():
    import psycopg2
    return psycopg2.connect(settings.DATABASE_URL.replace("+asyncpg", ""))


def _get_processing_status(response_id: str) -> str | None:
    conn = _get_db_conn()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT processing_status FROM interview_responses WHERE response_id = %s",
            (response_id,),
        )
        row = cursor.fetchone()
        cursor.close()
        return row[0] if row else None
    finally:
        conn.close()


def _set_processing_status(response_id: str, status: str) -> None:
    conn = _get_db_conn()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE interview_responses SET processing_status = %s WHERE response_id = %s",
            (status, response_id),
        )
        conn.commit()
        cursor.close()
    finally:
        conn.close()


def _is_cancelled(response_id: str) -> bool:
    status = (_get_processing_status(response_id) or "").lower()
    return status == "cancelled"


class GradingFailed(Exception):
    """Something needed for a score is missing. The text is shown to recruiters."""


def _save_failure(response_id: str, message: str) -> None:
    conn = _get_db_conn()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE interview_responses
            SET ai_score = NULL, ai_feedback = %s, processing_status = 'failed'
            WHERE response_id = %s AND processing_status <> 'cancelled'
            """,
            (json.dumps({"error": message}), response_id),
        )
        conn.commit()
        cursor.close()
    finally:
        conn.close()


async def _total_up(response_id: str) -> None:
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from sqlalchemy.pool import NullPool

    from app.models import InterviewResponse
    from app.services import results

    # own engine: this runs in its own event loop, outside the app
    engine = create_async_engine(
        settings.DATABASE_URL, poolclass=NullPool, connect_args={"statement_cache_size": 0}
    )
    try:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            response = await session.get(InterviewResponse, UUID(response_id))
            if response is not None:
                await results.record_interview(session, response.session_id)
                await session.commit()
    finally:
        await engine.dispose()


def finish_response(response_id: str) -> None:
    """After every answer, good or failed: the last one brings the total."""
    asyncio.run(_total_up(response_id))


def log_debug(step: str, data: dict):
    """Log processing steps to debug file."""
    entry = {
        "timestamp": datetime.utcnow().isoformat(),
        "step": step,
        "data": data,
    }
    
    # Append to log file
    logs = []
    if DEBUG_LOG_PATH.exists():
        try:
            logs = json.loads(DEBUG_LOG_PATH.read_text())
        except:
            logs = []
    
    logs.append(entry)
    
    # Keep last 100 entries
    logs = logs[-100:]
    DEBUG_LOG_PATH.write_text(json.dumps(logs, indent=2, default=str))
    
    print(f"[DEBUG] {step}: {data}")


def process_video_logic(
    response_id: str,
    video_url: str,
    question_text: str,
    reference_answer: str | None = None,
    rubric: str | None = None,
    rubric_checks: list[dict] | None = None,
) -> dict:
    """
    Core logic for video processing.
    
    Can be called directly (by BackgroundTasks) or via Celery wrapper.
    """
    import sys
    print(f"[VIDEO_WORKER] Starting processing for response_id={response_id}", file=sys.stderr)
    print(f"[VIDEO_WORKER] video_url={video_url.split('?')[0]}", file=sys.stderr)
    print(f"[VIDEO_WORKER] question_text={question_text[:50]}...", file=sys.stderr)
    
    log_debug("task_started", {
        "response_id": response_id,
        "video_url": video_url.split("?")[0],
        "question_text": question_text[:100] if question_text else None,
        "has_rubric": rubric is not None,
    })
    
    result_saved = False
    try:
        # Step 0: Mark as processing unless already cancelled
        if _is_cancelled(response_id):
            log_debug("task_cancelled_before_start", {"response_id": response_id})
            return {"status": "cancelled", "response_id": response_id}
        _set_processing_status(response_id, 'processing')

        if _is_cancelled(response_id):
            log_debug("task_cancelled_after_processing_mark", {"response_id": response_id})
            return {"status": "cancelled", "response_id": response_id}
        
        # Step 1: Transcribe video
        log_debug("transcription_started", {"response_id": response_id})
        
        # the organization picks the speech engine
        conn = _get_db_conn()
        try:
            organization_id = interview_grading.organization_of(conn.cursor(), response_id)
        finally:
            conn.close()
        headers = ai_service_headers(organization_id)

        with httpx.Client(timeout=300.0) as client:
            transcribe_response = client.post(
                f"{AI_SERVICE_URL}/transcribe/",
                headers=headers,
                json={"audio_url": video_url},
            )

        if transcribe_response.status_code != 200:
            raise GradingFailed("the recording could not be transcribed")
        transcribe_result = transcribe_response.json()
        transcript = (transcribe_result.get("transcript") or "").strip()
        confidence = transcribe_result.get("confidence")
        if not transcript:
            raise GradingFailed("no speech was found in the recording")
        
        log_debug("transcription_completed", {
            "response_id": response_id,
            "transcript_length": len(transcript),
            "confidence": confidence,
        })

        if _is_cancelled(response_id):
            log_debug("task_cancelled_after_transcription", {"response_id": response_id})
            return {"status": "cancelled", "response_id": response_id}
        
        # Step 2: grade against the approved checks
        conn = _get_db_conn()
        try:
            grading = interview_grading.grade_transcript(
                conn.cursor(), response_id, question_text, transcript, confidence
            )
        finally:
            conn.close()
        score = grading.score

        log_debug("evaluation_completed", {
            "response_id": response_id,
            "status": grading.status,
            "score": score,
        })

        # Step 2.5: Behavioral analysis (trial_c) — best-effort. A failure here
        # must never break transcription/scoring, so it is fully isolated.
        behavioral_analysis = None
        try:
            log_debug("behavioral_started", {"response_id": response_id})
            with httpx.Client(timeout=180.0) as client:
                behavioral_response = client.post(
                    f"{AI_SERVICE_URL}/behavioral/analyze",
                    headers=ai_service_headers(organization_id),
                    json={"video_url": video_url},
                )
                if behavioral_response.status_code == 200:
                    behavioral_analysis = behavioral_response.json()
                    log_debug("behavioral_completed", {
                        "response_id": response_id,
                        "dominant_emotion": behavioral_analysis.get("dominant_emotion"),
                    })
                else:
                    log_debug("behavioral_non_200", {
                        "response_id": response_id,
                        "status": behavioral_response.status_code,
                    })
        except Exception as exc:
            log_debug("behavioral_failed", {"response_id": response_id, "error": str(exc)})

        if _is_cancelled(response_id):
            log_debug("task_cancelled_after_evaluation", {"response_id": response_id})
            return {"status": "cancelled", "response_id": response_id}
        
        # Step 3: Update database
        log_debug("database_update_started", {"response_id": response_id})
        
        # Use synchronous database connection; do not overwrite if cancelled mid-flight.
        conn = _get_db_conn()
        cursor = conn.cursor()
        
        ai_feedback_payload = interview_grading.answer_feedback(grading)
        feedback = ai_feedback_payload["feedback"]

        cursor.execute(
            """
            UPDATE interview_responses
            SET transcript = %s,
                transcript_confidence = %s,
                ai_score = %s,
                ai_feedback = %s,
                behavioral_analysis = %s,
                processing_status = %s
            WHERE response_id = %s AND processing_status <> 'cancelled'
            """,
            (
                transcript,
                confidence,
                score,
                json.dumps(ai_feedback_payload),
                json.dumps(behavioral_analysis) if behavioral_analysis else None,
                'completed',
                response_id,
            )
        )
        conn.commit()
        if cursor.rowcount == 0:
            cursor.close()
            conn.close()
            log_debug("task_cancelled_before_db_commit", {"response_id": response_id})
            return {"status": "cancelled", "response_id": response_id}
        cursor.close()
        conn.close()

        result_saved = True
        log_debug("database_update_completed", {"response_id": response_id})

        finish_response(response_id)

        # Build comprehensive assessment report
        result = {
            "status": "completed",
            "response_id": response_id,
            "question": {
                "text": question_text,
                "reference_answer": reference_answer,
            },
            "answer": {
                "transcript": transcript,
                "confidence": confidence,
                "video_url": video_url.split("?")[0],
            },
            "evaluation": {
                "score": score,
                "feedback": feedback,
                "max_score": 100.0,
            },
            "processed_at": datetime.utcnow().isoformat(),
        }
        
        log_debug("task_completed", result)
        return result

    except Exception as exc:
        try:
            if not result_saved:
                message = str(exc) if isinstance(exc, GradingFailed) else "the grading service could not be reached"
                _save_failure(response_id, message)
                finish_response(response_id)
        except Exception as inner:
            log_debug("failure_not_saved", {"response_id": response_id, "error": type(inner).__name__})
        log_debug("task_error", {
            "response_id": response_id,
            "error": str(exc),
        })
        raise exc


@celery_app.task(bind=True, max_retries=3, default_retry_delay=30)
def compress_recordings(self, session_id: str, session_type: str) -> dict:
    """
    Compress raw WebM recordings (screen + webcam) to H.264/MP4 using ffmpeg-python.
    Dispatched as a background task after assessment/interview submission.

    session_type: "assessment" | "live_interview"
    """
    import os
    import ffmpeg as ffmpeg_lib

    table_map = {
        "assessment": (
            "ongoing_assessments",
            "session_id",
            [("recording_url", "screen_recording_compressed_url"),
             ("webcam_recording_url", "webcam_recording_compressed_url")],
        ),
        "live_interview": (
            "li_v2_sessions",
            "session_id",
            [("recording_url", "screen_recording_compressed_url"),
             ("webcam_recording_url", "webcam_recording_compressed_url")],
        ),
    }
    if session_type not in table_map:
        return {"status": "skipped", "reason": "unknown_session_type"}

    table, pk_col, column_pairs = table_map[session_type]

    conn = _get_db_conn()
    try:
        cur = conn.cursor()
        cur.execute(f"SELECT * FROM {table} WHERE {pk_col} = %s LIMIT 1", (session_id,))
        cols = [desc[0] for desc in cur.description]
        row = cur.fetchone()
        if not row:
            cur.close()
            return {"status": "skipped", "reason": "session_not_found"}
        record = dict(zip(cols, row))

        compressed: dict[str, str] = {}
        for raw_col, compressed_col in column_pairs:
            raw_path = record.get(raw_col)
            if not raw_path:
                continue
            # raw_path may be a URL like /static/... — resolve to filesystem path
            if raw_path.startswith("/static/"):
                abs_path = os.path.join(os.getcwd(), raw_path.lstrip("/"))
            else:
                abs_path = raw_path
            if not os.path.exists(abs_path):
                continue
            out_path = abs_path.rsplit(".", 1)[0] + "_compressed.mp4"
            try:
                (
                    ffmpeg_lib
                    .input(abs_path)
                    .output(
                        out_path,
                        vcodec="libx264",
                        crf=28,
                        preset="fast",
                        acodec="aac",
                        audio_bitrate="64k",
                    )
                    .overwrite_output()
                    .run(quiet=True)
                )
                # Build the same /static/... URL for the compressed file
                rel = os.path.relpath(out_path, os.getcwd()).replace("\\", "/")
                compressed[compressed_col] = "/" + rel
            except Exception as exc:
                # Log but don't fail the whole task for one file
                log_debug("compress_error", {"file": abs_path, "error": str(exc)})

        if compressed:
            set_clause = ", ".join(f"{col} = %s" for col in compressed)
            values = list(compressed.values()) + [session_id]
            cur.execute(
                f"UPDATE {table} SET {set_clause} WHERE {pk_col} = %s",
                values,
            )
            conn.commit()

        cur.close()
        return {"status": "completed", "session_id": session_id, "compressed": compressed}

    except Exception as exc:
        conn.rollback()
        log_debug("compress_task_error", {"session_id": session_id, "error": str(exc)})
        raise self.retry(exc=exc)
    finally:
        conn.close()


@celery_app.task(bind=True, max_retries=3)
def process_video_response(
    self,
    response_id: str,
    video_url: str,
    question_text: str,
    reference_answer: str | None = None,
    rubric_checks: list[dict] | None = None,
) -> dict:
    """Wrapper for Celery task."""
    try:
        return process_video_logic(
            response_id,
            video_url,
            question_text,
            reference_answer=reference_answer,
            rubric_checks=rubric_checks,
        )
    except Exception as exc:
        self.retry(exc=exc, countdown=2**self.request.retries)
