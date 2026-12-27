"""checks a bank question has to pass before it can be approved.

an issue is {code, level, message}. "error" blocks approval, "warning" is shown
to the recruiter who decides.
"""

import ast
import json
import re
from difflib import SequenceMatcher

from app.services import question_runner

LEVELS = {"Easy": 1, "Medium": 2, "Hard": 3}


def issue(code: str, message: str, level: str = "error") -> dict:
    return {"code": code, "level": level, "message": message}


def normalize_type(value) -> str:
    v = str(value or "").strip().lower()
    if v in {"mcq", "multiple choice", "multiple-choice", "multiplechoice", "true/false", "true false"}:
        return "mcq"
    if v in {"code", "coding", "programming"}:
        return "coding"
    return "essay"


def option_texts(options) -> list[str]:
    return [str(o.get("text", "")) if isinstance(o, dict) else str(o) for o in (options or [])]


def correct_indices(correct_answer) -> list[int]:
    ca = correct_answer or {}
    value = ca.get("correct_index")
    if value is None:
        value = ca.get("answer")
    if value is None:
        letter = ca.get("correct_option")
        if isinstance(letter, str) and len(letter) == 1:
            value = ord(letter.lower()) - ord("a")
    if value is None:
        return []
    values = value if isinstance(value, list) else [value]
    return [v for v in values if isinstance(v, int) and not isinstance(v, bool)]


def normalize_cases(cases) -> list:
    """the candidate judge reads `expected` and `is_hidden`, editors send camel case."""
    out = []
    for case in cases or []:
        if not isinstance(case, dict):
            continue
        case = dict(case)
        for old in ("expectedOutput", "expected_output", "output"):
            value = case.pop(old, None)
            if case.get("expected") in (None, "") and value is not None:
                case["expected"] = value
        if "isHidden" in case:
            case["is_hidden"] = case.pop("isHidden")
        out.append(case)
    return out


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", str(text).lower())


def find_duplicate(text: str, others: list[str]) -> str | None:
    words = _words(text)
    if not words:
        return None
    joined = " ".join(words)
    for other in others:
        other_words = _words(other or "")
        if not other_words:
            continue
        overlap = len(set(words) & set(other_words)) / len(set(words) | set(other_words))
        if overlap >= 0.8 or SequenceMatcher(None, joined, " ".join(other_words)).ratio() >= 0.9:
            return other
    return None


def _check_mcq(config: dict, correct_answer) -> list[dict]:
    options = [o.strip() for o in option_texts(config.get("options"))]
    if len(options) < 2 or not all(options):
        return [issue("options", "Needs at least two options and none may be empty.")]
    found = []
    if len({o.lower() for o in options}) != len(options):
        found.append(issue("duplicate_option", "Two options are the same."))
    correct = correct_indices(correct_answer)
    if len(correct) != 1 or not 0 <= correct[0] < len(options):
        found.append(issue("correct_answer", "Exactly one option must be marked correct."))
        return found
    right = options[correct[0]]
    others = [o for i, o in enumerate(options) if i != correct[0]]
    longest = max(len(o) for o in others)
    if len(right) > longest * 1.8 and len(right) - longest > 15:
        found.append(issue("give_away", "The correct option is much longer than the others.", "warning"))
    if any(re.search(r"\b(all|none) of the (above|these)\b", o.lower()) for o in options):
        found.append(issue("give_away", "Avoid 'all of the above' or 'none of the above'.", "warning"))
    return found


def _check_essay(config: dict) -> list[dict]:
    checks = config.get("rubric_yes_no_checks")
    texts = [str(c.get("check", "")).strip() for c in checks or [] if isinstance(c, dict)]
    if len([t for t in texts if t]) < 2:
        return [issue("rubric", "Needs a rubric with at least two yes/no checks.")]
    found = []
    if not all(texts):
        found.append(issue("rubric", "A rubric check is empty."))
    if any("rubric criterion" in t.lower() for t in texts):
        found.append(issue("rubric_generic", "Some rubric checks are placeholders, write real ones.", "warning"))
    return found


def _value(raw):
    if not isinstance(raw, str):
        return raw
    for parse in (json.loads, ast.literal_eval):
        try:
            return parse(raw.strip())
        except (ValueError, SyntaxError, TypeError):
            continue
    return raw.strip()


def _check_coding(config: dict, correct_answer) -> list[dict]:
    cases = normalize_cases(config.get("test_cases"))
    if not cases or any(c.get("expected") in (None, "") for c in cases):
        return [issue("tests", "Needs test cases, each with an expected output.")]
    solution = (correct_answer or {}).get("reference_solution") or config.get("reference_solution")
    if not solution:
        return [issue("reference_solution", "Not verified: there is no reference solution.")]
    language = str(config.get("language") or "python").lower()
    result = question_runner.run(language, solution, [{"input": c.get("input", "")} for c in cases], config)
    if result is None:
        return [issue("not_verified", "Not verified: no code runner is available.")]
    status, outputs = result
    if status != "ok":
        return [issue("reference_failed", f"Not verified: the reference solution ended with {status}.")]
    failed = [
        i + 1
        for i, case in enumerate(cases)
        if i >= len(outputs) or _value(outputs[i]) != _value(case["expected"])
    ]
    if failed:
        numbers = ", ".join(map(str, failed))
        return [issue("reference_failed", f"The reference solution fails test case {numbers}.")]
    return []


def check_question(
    question_type: str,
    text: str,
    config: dict,
    correct_answer: dict | None,
    bank_texts: list[str] | None = None,
) -> list[dict]:
    if not str(text or "").strip():
        return [issue("text", "The question text is empty.")]
    kind = normalize_type(question_type)
    if kind == "mcq":
        found = _check_mcq(config, correct_answer)
    elif kind == "coding":
        found = _check_coding(config, correct_answer)
    else:
        found = _check_essay(config)
    match = find_duplicate(text, bank_texts or [])
    if match:
        found.append(issue("duplicate", f"Very close to a question already in the bank: {match[:120]}", "warning"))
    return found


def blocking(issues: list[dict] | None) -> list[dict]:
    return [i for i in issues or [] if i.get("level") == "error"]
