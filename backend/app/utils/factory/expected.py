"""what each stored result should be, worked out from the evidence alone.

deliberately does not use generate.py: points come from the answer key, rubric sentences
found in the text, and by actually running the submitted code.
"""

import json
import shutil
import subprocess
import sys
from functools import lru_cache

from . import catalog
from .core import CONSENT_VERSION

_PY = """
import json, sys
namespace = {}
payload = json.load(sys.stdin)
try:
    exec(payload["code"], namespace)
    function = namespace[payload["name"]]
except Exception:
    function = None
out = []
for text in payload["inputs"]:
    try:
        out.append(json.dumps(function(json.loads(text))) if function else None)
    except Exception:
        out.append(None)
print(json.dumps(out))
"""


@lru_cache(maxsize=None)
def passed_cases(code: str, language: str, cases: tuple) -> int:
    """run the code on every case; expected values stay out of the child process."""
    inputs = [i for i, _ in cases]
    if language == "python":
        name = code.split("def ", 1)[1].split("(", 1)[0]
        run = subprocess.run([sys.executable, "-I", "-c", _PY], capture_output=True, text=True, timeout=30,
                             input=json.dumps({"code": code, "name": name, "inputs": inputs}))
        outputs = [None if o is None else json.loads(o) for o in json.loads(run.stdout)]
    else:
        node = shutil.which("node")
        if not node:
            raise RuntimeError("node is needed to score the javascript answers")
        name = code.split("function ", 1)[1].split("(", 1)[0]
        script = (f"{code}\nconsole.log(JSON.stringify({json.dumps(inputs)}.map(t => "
                  f"{{ try {{ return {name}(JSON.parse(t)) }} catch {{ return null }} }})))")
        run = subprocess.run([node, "-e", script], capture_output=True, text=True, timeout=30)
        outputs = json.loads(run.stdout) if run.returncode == 0 else [None] * len(inputs)
    wanted = [e if language != "python" else json.loads(e) for _, e in cases]
    return sum(got == want for got, want in zip(outputs, wanted))


def _checks_met(text: str, checks: list) -> list[int]:
    return [i for i, c in enumerate(checks) if any(s in text for s in c["sentences"])]


def _spec_by_text():
    essays, spoken = {}, {}
    for spec in catalog.POSITIONS.values():
        for essay in catalog.essays(spec):
            essays[essay["text"]] = essay["checks"]
        for q in spec["interview"]:
            spoken[q["text"]] = q["checks"]
    return essays, spoken


def _index(rows: dict, table: str, key: str) -> dict:
    out = {}
    for row in rows.get(table, []):
        out.setdefault(row[key], []).append(row)
    return out


def compute(ds) -> list[dict]:
    """one record per candidate stage."""
    essays, spoken = _spec_by_text()
    questions = {q["question_id"]: q for q in ds.rows.get("question_bank", [])}
    answers = _index(ds.rows, "candidate_answers", "session_id")
    responses = _index(ds.rows, "interview_responses", "session_id")
    live = {s["session_id"]: s for s in ds.rows.get("li_v2_sessions", [])}
    stages = {s["stage_id"]: s for s in ds.rows.get("group_pipeline_stages", [])}
    rated = {text: level for spec in catalog.POSITIONS.values() for dim in spec["live"]
             for level, text in dim["answers"].items()}
    consented = {c["candidate_id"] for c in ds.consents if c["version"] == CONSENT_VERSION}
    owner = {a["application_id"]: a["candidate_id"] for a in ds.rows.get("candidate_applications", [])}
    out = []
    for progress in ds.rows.get("candidate_pipeline_progress", []):
        stage = stages[progress["stage_id"]]["stage_type"]
        pid = str(progress["progress_id"])
        score, status = None, None
        if progress["completed_at"] is not None:
            status = "graded"
            if stage == "assessment":
                score = 0
                for row in answers.get(progress["session_id"], []):
                    q, data = questions[row["question_id"]], row["answer_data"]
                    if q["question_type"] == "mcq":
                        score += row["points_max"] * (data["selected_option"] == q["correct_answer"]["correct_index"])
                    elif q["question_type"] == "essay":
                        checks = essays[q["question_text"]]
                        score += row["points_max"] * len(_checks_met(data["text"], checks)) // len(checks)
                    else:
                        cases = tuple((c["input"], c["expected"]) for c in q["question_config"]["test_cases"])
                        score += row["points_max"] * passed_cases(data["code"], data["language"].lower(), cases) // len(cases)
            elif stage == "ai_interview":
                given = responses.get(progress["session_id"], [])
                texts = [r["transcript"] or "" for r in given]
                confidences = [float(r["transcript_confidence"] or 0) for r in given]
                if not all(texts) or sum(confidences) / len(confidences) < 0.6:
                    status = "needs_review"
                else:
                    met = total = 0
                    for r in given:
                        checks = spoken[r["question_text"]]
                        met += len(_checks_met(r["transcript"], checks))
                        total += len(checks)
                    score = round(100 * met / total, 2)
            else:
                said = [t["text"] for t in live[progress["session_id"]]["transcript"] if t["role"] == "candidate"]
                ratings = [rated[text] for text in said]
                score = round((sum(ratings) / len(ratings) - 1) / 2 * 100, 2)
        faults = ds.conditions.get(pid, [])
        if "ai_down" in faults:
            status = "grading_failed"
        elif "judges_disagree" in faults:
            status = "needs_review"
        if status != "graded":
            score = None
        mark = catalog.PASS_MARKS[stage]
        verdict = "not_graded" if score is None else "meets" if score >= mark else "below"
        out.append({"progress_id": pid, "stage": stage, "grading_status": status, "ai_score": score,
                    "pass_mark": mark, "verdict": verdict,
                    "advance": {"meets": "allowed", "below": "needs_reason", "not_graded": "refused"}[verdict],
                    "recording_upload": "allowed" if owner[progress["application_id"]] in consented else "refused"})
    return out


def compare(ds) -> list[str]:
    """differences between what is stored and what the evidence supports."""
    problems = []
    for want in compute(ds):
        stored = ds.results[want["progress_id"]]
        status = stored["grading_status"]
        # waiting and in-flight states are not visible in the evidence
        if status in ("graded", "needs_review", "grading_failed") and want["grading_status"] != status:
            problems.append(f"{want['progress_id']}: stored {status}, evidence says {want['grading_status']}")
        if status == "graded" and stored["ai_score"] != want["ai_score"]:
            problems.append(f"{want['progress_id']}: stored score {stored['ai_score']}, evidence gives {want['ai_score']}")
    return problems


def grading_book(ds) -> list[dict]:
    """true verdicts and quotes per written or spoken answer, for the fake ai server."""
    essays, spoken = _spec_by_text()
    questions = {q["question_id"]: q for q in ds.rows.get("question_bank", [])}
    pairs = [(a["answer_data"]["text"], essays[questions[a["question_id"]]["question_text"]])
             for a in ds.rows.get("candidate_answers", []) if "text" in a["answer_data"]]
    pairs += [(r["transcript"], spoken[r["question_text"]])
              for r in ds.rows.get("interview_responses", []) if r["transcript"]]
    book = {}
    for text, checks in pairs:
        book[text] = [
            {"id": i + 1, "check": c["check"],
             "verdict": "met" if any(s in text for s in c["sentences"]) else "not_met",
             "quote": next((s for s in c["sentences"] if s in text), "")}
            for i, c in enumerate(checks)
        ]
    return [{"text": text, "checks": checks} for text, checks in book.items()]
