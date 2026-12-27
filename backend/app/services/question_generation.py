"""coverage plan and per question generation for the bank."""

from app.services import question_ai
from app.services.question_checks import (
    LEVELS,
    check_question,
    issue,
    normalize_cases,
    normalize_type,
)

MAX_QUESTIONS = 60
MAX_PLAN_SKILLS = 10


def job_skills(required_skills) -> list[str]:
    names = [s.get("name") if isinstance(s, dict) else s for s in required_skills or []]
    return list(dict.fromkeys(str(n).strip() for n in names if n and str(n).strip()))


def build_plan(skills: list[str], types: list[str], levels: list[str], language: str, code_language: str) -> list[dict]:
    """one cell per skill x level x type, one question each until the plan is full."""
    cells = []
    total = 0
    for level in levels:
        for kind in types:
            for skill in skills[:MAX_PLAN_SKILLS]:
                count = 1 if total < MAX_QUESTIONS else 0
                total += count
                kind_n = normalize_type(kind)
                cells.append(
                    {
                        "skill": skill,
                        "level": level,
                        "type": kind_n,
                        "language": code_language if kind_n == "coding" else language,
                        "count": count,
                    }
                )
    return cells


def to_row(cell: dict, question: dict) -> dict:
    """shape a generated question into the bank columns."""
    kind = normalize_type(cell["type"])
    config: dict = {"explanation": question.get("explanation"), "skill": cell["skill"]}
    correct = None
    if kind == "mcq":
        config["options"] = [str(o) for o in question.get("options") or []]
        config["multiple_correct"] = False
        if question.get("correct_answer") is not None:
            correct = {"answer": question["correct_answer"]}
    elif kind == "essay":
        config["rubric"] = question.get("rubric")
        config["rubric_yes_no_checks"] = question.get("rubric_yes_no_checks")
        config["reference_answer"] = question.get("reference_answer")
        config["max_words"] = question.get("max_words") or 500
    else:
        config["language"] = cell.get("language") or "python"
        config["function_name"] = question.get("function_name")
        config["starter_code"] = question.get("starter_code")
        config["test_cases"] = normalize_cases(question.get("test_cases"))
        config["examples"] = question.get("examples")
        config["constraints"] = question.get("constraints")
        if question.get("reference_solution"):
            correct = {"reference_solution": question["reference_solution"]}
    return {
        "question_type": kind,
        "question_text": str(question["text"]).strip(),
        "question_config": config,
        "correct_answer": correct,
        "category": cell["skill"][:50],
        "difficulty": LEVELS.get(cell["level"], 2),
        "tags": [cell["skill"]],
    }


def review(row: dict, bank_texts: list[str], organization_id) -> list[dict]:
    """deterministic checks plus the second critic pass."""
    found = check_question(
        row["question_type"], row["question_text"], row["question_config"], row["correct_answer"], bank_texts
    )
    try:
        problems = question_ai.critique(
            {
                "type": row["question_type"],
                "text": row["question_text"],
                "correct_answer": row["correct_answer"],
                **row["question_config"],
            },
            organization_id,
        )
        found += [issue("critic", p, "warning") for p in problems]
    except question_ai.QuestionAIError as exc:
        found.append(issue("critic_unavailable", f"Second review did not run: {exc}", "warning"))
    return found


def generate_row(cell: dict, job: dict, organization_id, avoid: list[str], note: str = "", previous: dict | None = None) -> dict:
    question = question_ai.generate_one(
        {"cell": cell, "job": job, "avoid": avoid[-20:], "note": note, "previous": previous},
        organization_id,
    )
    return to_row(cell, question)
