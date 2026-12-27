"""no invented transcript, no invented confidence, language is detected."""
import asyncio
import base64
import os
import sys
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from routers import transcribe  # noqa: E402
from services import whisper  # noqa: E402

AUDIO = "data:audio/wav;base64," + base64.b64encode(b"RIFF....").decode()


def segment(text, logprob=-0.2):
    return SimpleNamespace(text=text, start=0.0, end=1.0, avg_logprob=logprob)


class Model:
    def __init__(self, language, segments):
        self.language, self.segments, self.asked = language, segments, []

    def transcribe(self, path, language=None, beam_size=5):
        self.asked.append(language)
        return iter(self.segments), SimpleNamespace(language=language or self.language, duration=1.0)


def use(monkeypatch, language, segments):
    model = Model(language, segments)
    monkeypatch.setattr(whisper, "get_model", lambda: model)
    monkeypatch.setattr(whisper, "_decode_audio", lambda path: [])
    monkeypatch.setattr(whisper, "get_midad", lambda: SimpleNamespace(transcribe=lambda wav: "ازيك"))
    return model


def run(engine="midad"):
    return asyncio.run(whisper.transcribe_audio(AUDIO, engine=engine))


def test_language_is_detected_and_confidence_comes_from_the_model(monkeypatch):
    model = use(monkeypatch, "en", [segment("hello")])
    result = run()
    assert model.asked == [None]
    assert (result["transcript"], result["engine"], result["language"]) == ("hello", "whisper", "en")
    assert result["confidence"] == 0.819


def test_arabic_goes_to_midad_without_a_confidence(monkeypatch):
    use(monkeypatch, "ar", [segment("x")])
    result = run()
    assert (result["transcript"], result["engine"], result["confidence"]) == ("ازيك", "midad", None)
    assert run("whisper")["engine"] == "whisper"


@pytest.mark.parametrize("error,status", [("engine_unavailable", 503), ("no_speech", 422)])
def test_failures_are_errors_not_text(monkeypatch, error, status):
    use(monkeypatch, "en", [])
    if error == "engine_unavailable":
        def broken():
            raise whisper.TranscriptionError(error, "no model")

        monkeypatch.setattr(whisper, "get_model", broken)
    app = FastAPI()
    app.include_router(transcribe.router, prefix="/transcribe")
    response = TestClient(app).post("/transcribe/", json={"audio_url": AUDIO})
    assert response.status_code == status
    assert response.json()["detail"]["code"] == error
    assert "transcript" not in response.json()


def test_nothing_in_the_service_can_make_up_a_transcript():
    with open(whisper.__file__) as source:
        text = source.read().lower()
    assert "mock" not in text and "0.95" not in text


@pytest.mark.parametrize(
    "text,detected,language",
    [("hello there", "en", "en"), ("ازيك عامل ايه", "ar", "ar"), ("عملنا caching للصفحة", "ar", "mixed"), ("bonjour", "fr", None)],
)
def test_result_names_the_answer_language(monkeypatch, text, detected, language):
    use(monkeypatch, detected, [segment(text)])
    assert run("whisper")["answer_language"] == language


@pytest.mark.parametrize("saved, engine", [("faster_whisper_local", "whisper"), ("google_stt", None), (None, None)])
def test_saved_speech_engine_is_mapped(monkeypatch, saved, engine):
    asked = []

    async def ai_settings(organization_id):
        return {"speech": {"stt": saved}} if saved else {}

    async def transcribe_audio(url, language, chosen):
        asked.append(chosen)
        return {"transcript": "hi"}

    monkeypatch.setattr(transcribe, "get_ai_settings", ai_settings)
    monkeypatch.setattr(transcribe, "transcribe_audio", transcribe_audio)
    asyncio.run(transcribe.transcribe(transcribe.TranscribeRequest(audio_url="u")))
    assert asked == [engine]
