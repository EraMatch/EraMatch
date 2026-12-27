"""
Transcription router - audio/video to text, whisper or midad.
"""
import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from config import settings
from services.llm_client import get_ai_settings, organization_var
from services.whisper import TranscriptionError, transcribe_audio

router = APIRouter()
logger = logging.getLogger(__name__)

# the settings page names engines its own way
ENGINES = {"faster_whisper_local": "whisper"}


class TranscribeRequest(BaseModel):
    """Request body for transcription."""
    audio_url: str
    language: str | None = None  # None detects it


class TranscribeResponse(BaseModel):
    """Response from transcription."""
    transcript: str
    confidence: float | None = None  # midad gives none
    engine: str | None = None
    duration: float | None = None
    language: str | None = None
    answer_language: str | None = None  # ar | en | mixed


@router.post("/", response_model=TranscribeResponse)
async def transcribe(request: TranscribeRequest):
    """422 when the recording is the problem, 503 when the engine is."""
    ai_settings = await get_ai_settings(organization_var.get())
    chosen = (ai_settings.get("speech") or {}).get("stt")
    engine = ENGINES.get(chosen)
    if chosen and not engine:
        logger.warning("stt %s is not available for recordings, using %s", chosen, settings.STT_ENGINE)
    try:
        result = await transcribe_audio(request.audio_url, request.language, engine)
    except TranscriptionError as exc:
        status = 503 if exc.code == "engine_unavailable" else 422
        raise HTTPException(status_code=status, detail={"code": exc.code, "message": str(exc)})
    return TranscribeResponse(**result)
