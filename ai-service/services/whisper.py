"""
speech to text. whisper detects the language; arabic goes to midad when the
engine is midad. a failure raises TranscriptionError, there is no stand-in text.
"""
import asyncio
import base64
import logging
import math
import os
import re
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor

import httpx

from config import settings

logger = logging.getLogger(__name__)

_executor = ThreadPoolExecutor(max_workers=2)
_lock = threading.Lock()
_model = None
_midad = None


class TranscriptionError(Exception):
    """code: audio_unreadable | no_speech | engine_unavailable"""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def answer_language(transcript: str, detected: str | None) -> str | None:
    """ar, en or mixed, by the script of the words. none for other languages."""
    arabic = len(re.findall(r"[\u0621-\u064a]+", transcript))
    latin = len(re.findall(r"[A-Za-z]+", transcript))
    if arabic and latin and min(arabic, latin) / (arabic + latin) >= 0.1:
        return "mixed"
    if arabic > latin:
        return "ar"
    return "en" if latin and detected in ("en", "ar") else None


def get_model():
    global _model
    with _lock:
        if _model is None:
            try:
                from faster_whisper import WhisperModel

                _model = WhisperModel(
                    settings.WHISPER_MODEL,
                    device=settings.WHISPER_DEVICE,
                    compute_type=settings.WHISPER_COMPUTE_TYPE,
                    download_root=os.path.expanduser("~/.cache/huggingface/hub"),
                )
            except Exception as exc:
                raise TranscriptionError("engine_unavailable", f"whisper did not load: {exc}") from exc
    return _model


def get_midad():
    global _midad
    with _lock:
        if _midad is None:
            try:
                from services.midad import Midad

                _midad = Midad(settings.MIDAD_MODEL_DIR, settings.MIDAD_MODEL_REPO)
            except Exception as exc:
                raise TranscriptionError("engine_unavailable", f"midad did not load: {exc}") from exc
    return _midad


def _decode_audio(path: str):
    from faster_whisper.audio import decode_audio

    return decode_audio(path, sampling_rate=16000)


def _fetch(audio_url: str) -> str:
    """data uri or http url to a temp file."""
    try:
        if audio_url.startswith("data:"):
            header, data = audio_url.split(",", 1)
            suffix = ".mp4" if "video/mp4" in header else ".wav" if "audio/wav" in header else ".webm"
            content = base64.b64decode(data)
        else:
            response = httpx.get(audio_url, timeout=120.0)
            response.raise_for_status()
            suffix = ".mp4" if "video" in response.headers.get("content-type", "") else ".webm"
            content = response.content
    except (httpx.HTTPError, ValueError) as exc:
        raise TranscriptionError("audio_unreadable", f"could not fetch the recording: {exc}") from exc
    handle, path = tempfile.mkstemp(suffix=suffix)
    with os.fdopen(handle, "wb") as file:
        file.write(content)
    return path


def _transcribe(path: str, language: str | None, engine: str) -> dict:
    model = get_model()
    try:
        # segments are lazy, so asking only for the language stays cheap
        segments, info = model.transcribe(path, language=language, beam_size=5)
        if engine == "midad" and info.language == "ar":
            text, confidence, used = get_midad().transcribe(_decode_audio(path)), None, "midad"
        else:
            segments = list(segments)
            text = " ".join(s.text.strip() for s in segments)
            spoken = sum(s.end - s.start for s in segments)
            confidence = (
                round(math.exp(sum(s.avg_logprob * (s.end - s.start) for s in segments) / spoken), 3)
                if spoken
                else None
            )
            used = "whisper"
    except TranscriptionError:
        raise
    except Exception as exc:
        raise TranscriptionError("audio_unreadable", f"could not transcribe the recording: {exc}") from exc
    if not text.strip():
        raise TranscriptionError("no_speech", "no speech found in the recording")
    return {
        "transcript": text.strip(),
        "confidence": confidence,
        "duration": info.duration,
        "language": info.language,
        "answer_language": answer_language(text, info.language),
        "engine": used,
    }


def _run(audio_url: str, language: str | None, engine: str) -> dict:
    path = _fetch(audio_url)
    try:
        return _transcribe(path, language, engine)
    finally:
        os.unlink(path)


async def transcribe_audio(audio_url: str, language: str | None = None, engine: str | None = None) -> dict:
    """language None means detect. runs in a thread."""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(_executor, _run, audio_url, language, engine or settings.STT_ENGINE)
