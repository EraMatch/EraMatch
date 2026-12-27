"""
Allowed AI settings. Anything not listed here is rejected, so there is no way
to set a key or a server address.
"""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Task = Literal[
    "grading_a", "grading_b", "cv_parsing", "question_generation",
    "question_critic", "github_analysis", "interviewer", "ranking",
]
Provider = Literal["nvidia", "ollama"]
OcrEngine = Literal["ocria_nano", "none"]
SttEngine = Literal["google_stt", "faster_whisper_local"]

# a model name, never an address
MODEL_PATTERN = r"^[A-Za-z0-9](?:/?[A-Za-z0-9._:-]){0,99}$"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ModelChoice(Strict):
    provider: Provider
    model: str = Field(pattern=MODEL_PATTERN)


class TaskModel(ModelChoice):
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_tokens: int | None = Field(default=None, ge=1, le=32000)
    fallback: ModelChoice | None = None


class Limits(Strict):
    daily_calls: int | None = Field(default=None, ge=0, le=1_000_000)


class Ocr(Strict):
    engine: OcrEngine | None = None


class Speech(Strict):
    stt: SttEngine | None = None


class AISettings(Strict):
    models: dict[Task, TaskModel] = Field(default_factory=dict)
    limits: Limits = Field(default_factory=Limits)
    ocr: Ocr = Field(default_factory=Ocr)
    speech: Speech = Field(default_factory=Speech)

    @model_validator(mode="after")
    def _graders_differ(self):
        a, b = self.models.get("grading_a"), self.models.get("grading_b")
        if a and b and (a.provider, a.model) == (b.provider, b.model):
            raise ValueError("grading a and grading b must use different models")
        return self


class UnlockRequest(Strict):
    password: str


class ApplyRequest(Strict):
    settings: AISettings
    version: str | None = None  # last change the editor has seen


class GrantRequest(Strict):
    granted: bool
