"""
Everything the candidate portal may receive about a question.

A field that is not listed here never reaches the browser, so answers, rubrics,
reference solutions and hidden tests stay on the server.
"""
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


class CandidateModel(BaseModel):
    model_config = ConfigDict(extra="ignore")


class Example(CandidateModel):
    input: Any = None
    output: Any = None
    explanation: Any = None


class VisibleTestCase(CandidateModel):
    input: Any = None
    expected: Any = None
    expected_output: Any = None
    is_hidden: bool = False


class BaseConfig(CandidateModel):
    difficulty: Any = None
    topics: Any = None


class McqConfig(BaseConfig):
    options: list[str] = Field(default_factory=list)
    multiple_correct: bool | None = None


class CodingConfig(BaseConfig):
    language: str | None = None
    starter_code: Any = None
    function_name: str | None = None
    input_format: Any = None
    output_format: Any = None
    examples: list[Example] | None = None
    constraints: Any = None
    test_cases: list[VisibleTestCase] | None = None
    hidden_test_count: int = 0
    max_attempts: int | None = None
    time_limit: Any = None
    memory_limit: Any = None


class EssayConfig(BaseConfig):
    max_words: int | None = None


_CONFIGS = {
    "mcq": McqConfig,
    "multiple choice": McqConfig,
    "multiple-choice": McqConfig,
    "multiplechoice": McqConfig,
    "true/false": McqConfig,
    "true false": McqConfig,
    "code": CodingConfig,
    "coding": CodingConfig,
    "programming": CodingConfig,
}


def is_hidden_case(case: dict) -> bool:
    return bool(case.get("is_hidden") or case.get("isHidden"))


def candidate_config(question_type: str | None, config: dict | None) -> dict:
    model = _CONFIGS.get(str(question_type or "").strip().lower(), EssayConfig)
    data = dict(config or {})
    if model is McqConfig:
        # options may be stored as objects that also say which one is right
        data["options"] = [
            str(o.get("text", "")) if isinstance(o, dict) else str(o) for o in data.get("options") or []
        ]
    if model is CodingConfig:
        cases = [c for c in data.get("test_cases") or [] if isinstance(c, dict)]
        data["test_cases"] = [c for c in cases if not is_hidden_case(c)]
        data["hidden_test_count"] = sum(map(is_hidden_case, cases))
        data["examples"] = [e for e in data.get("examples") or [] if isinstance(e, dict)]
    return model.model_validate(data).model_dump(exclude_none=True)


class CandidateQuestion(CandidateModel):
    question_id: str
    assignment_id: str | None = None
    section_title: str | None = None
    question_type: str
    question_text: str
    question_config: dict = Field(default_factory=dict)
    points: int = 10
    order: int | None = None

    @model_validator(mode="after")
    def _limit_config(self):
        self.question_config = candidate_config(self.question_type, self.question_config)
        return self


class CandidateSection(CandidateModel):
    section_id: str
    section_title: str
    question_type: str | None = None
    variants_to_select: int | None = None
    total_in_pool: int = 0
    questions: list[CandidateQuestion]


class CandidateInterviewQuestion(CandidateModel):
    id: str
    text: str

    @model_validator(mode="before")
    @classmethod
    def _text_ids(cls, data):
        return {**data, "id": str(data.get("id")), "text": str(data.get("text") or "")}
