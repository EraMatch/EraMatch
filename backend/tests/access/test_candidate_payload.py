"""The candidate portal receives only the listed question fields."""
import json

import pytest

import app.models as m
from app.schemas import candidate_questions as schema

BASE = "/api/v1/assessment"
SECRET = "SECRET-ANSWER"

# adding a field means the candidate receives it, so it has to be added here on purpose
ALLOWED = {
    schema.CandidateQuestion: {
        "question_id", "assignment_id", "section_title", "question_type",
        "question_text", "question_config", "points", "order",
    },
    schema.CandidateSection: {
        "section_id", "section_title", "question_type", "variants_to_select",
        "total_in_pool", "questions",
    },
    schema.McqConfig: {"difficulty", "topics", "options", "multiple_correct"},
    schema.CodingConfig: {
        "difficulty", "topics", "language", "starter_code", "function_name", "input_format",
        "output_format", "examples", "constraints", "test_cases", "hidden_test_count",
        "max_attempts", "time_limit", "memory_limit",
    },
    schema.EssayConfig: {"difficulty", "topics", "max_words"},
    schema.VisibleTestCase: {"input", "expected", "expected_output", "is_hidden"},
    schema.Example: {"input", "output", "explanation"},
    schema.CandidateInterviewQuestion: {"id", "text"},
}

GRADING = {
    "correct_answer": {"answer": SECRET},
    "reference_answer": SECRET,
    "reference_solution": SECRET,
    "rubric": SECRET,
    "rubric_yes_no_checks": [SECRET],
    "explanation": SECRET,
    "expected_keywords": [SECRET],
}
QUESTIONS = {
    "mcq": {"options": [{"text": "a", "is_correct": True}, "b"], **GRADING},
    "coding": {
        "starter_code": "def f(x):",
        "test_cases": [
            {"input": "1", "expected": "2", "note": SECRET},
            {"input": SECRET, "expected": SECRET, "is_hidden": True},
            {"input": SECRET, "expected": SECRET, "isHidden": True},
        ],
        **GRADING,
    },
    "essay": {"max_words": 100, **GRADING},
}


@pytest.mark.parametrize("model", ALLOWED, ids=lambda model: model.__name__)
def test_no_unlisted_field_in_the_schema(model):
    assert set(model.model_fields) == ALLOWED[model]


@pytest.mark.parametrize("kind", QUESTIONS)
def test_grading_data_is_dropped(kind):
    sent = schema.CandidateQuestion(
        question_id="1", question_type=kind, question_text="?",
        question_config=QUESTIONS[kind], correct_answer={"answer": SECRET},
    ).model_dump()
    assert SECRET not in json.dumps(sent) and "is_correct" not in json.dumps(sent)
    assert "correct_answer" not in sent


@pytest.fixture
def assessment(db, two_orgs):
    mine, other = two_orgs
    group = m.CandidateGroup(position_id=mine.position.id, organization_id=mine.org.id, group_name="g")
    test = m.Assessment(organization_id=mine.org.id, title="t", status="published")
    db.add(group)
    db.commit()
    db.add(test)
    db.commit()
    stage = m.GroupStageConfig(
        group_id=group.id, organization_id=mine.org.id, stage_type="assessment",
        stage_order=1, config_id=test.id, state="active",
    )
    db.add(stage)
    mine.application.group_id = group.id
    db.add(mine.application)
    db.commit()
    db.add(m.CandidateStageProgress(
        application_id=mine.application.id, stage_id=stage.stage_id, status="unlocked"
    ))
    for order, (kind, config) in enumerate(QUESTIONS.items(), 1):
        question = m.QuestionBank(
            organization_id=mine.org.id, question_type=kind, question_text=kind,
            question_config=config, correct_answer={"answer": 1, "reference_answer": SECRET},
        )
        section = m.AssessmentSection(
            assessment_id=test.id, section_order=order, question_type=kind, selection_strategy="fixed"
        )
        db.add(question)
        db.add(section)
        db.commit()
        db.add(m.SectionQuestionPool(section_id=section.id, question_id=question.id))
        db.commit()
    return mine, other, {"assessment_id": str(test.id), "stage_id": str(stage.stage_id)}


def give_consent(client, headers):
    version = client.get("/api/v1/candidate/consent", headers=headers).json()["version"]
    assert client.post("/api/v1/candidate/consent", json={"version": version}, headers=headers).status_code == 200


def test_config_start_and_resume_send_no_grading_data(client, assessment):
    mine, other, body = assessment
    headers = mine.headers["candidate"]
    config = client.get(f"{BASE}/config", headers=headers)
    assert client.post(f"{BASE}/start", json=body, headers=headers).status_code == 403  # no consent yet
    give_consent(client, headers)
    started = client.post(f"{BASE}/start", json=body, headers=headers)
    resumed = client.post(f"{BASE}/start", json=body, headers=headers)
    after = client.get(f"{BASE}/config", headers=headers)
    for reply in (config, started, resumed, after):
        assert reply.status_code == 200, reply.text
        assert SECRET not in reply.text
    assert len(started.json()["questions"]) == len(resumed.json()["questions"]) == 3
    coding = next(q for q in resumed.json()["questions"] if q["question_type"] == "coding")
    assert coding["question_config"]["hidden_test_count"] == 2

    mcq = next(q for q in started.json()["questions"] if q["question_type"] == "mcq")
    saved = client.post(
        f"{BASE}/answer", headers=headers,
        json={
            "session_id": started.json()["session_id"],
            "question_id": mcq["question_id"],
            "answer_data": {"selected": 1},
        },
    )
    assert saved.status_code == 200, saved.text
    assert set(saved.json()) == {"answer_id", "message"}

    # staff tokens and candidates of another organization get nothing
    for headers in (mine.headers["hr"], mine.headers["admin"], {}):
        assert client.get(f"{BASE}/config", headers=headers).status_code in (401, 422)
    theirs = other.headers["candidate"]
    give_consent(client, theirs)
    assert client.get(f"{BASE}/config", headers=theirs).status_code == 404
    assert client.post(f"{BASE}/start", json=body, headers=theirs).status_code == 404
