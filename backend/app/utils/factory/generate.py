"""build the whole data set in memory. no database, no network."""

import base64
import hashlib
import os
from datetime import date, timedelta
from decimal import Decimal

import bcrypt

from . import catalog, people
from .core import ANCHOR, Dataset, day, later, slug
from .github import build_account

PROFILES = ("story", "states", "volume", "demo")
STAGE_START = {"assessment": day(11, 2), "ai_interview": day(11, 16), "live_interview": day(11, 30)}
STATES = (
    "not_started", "in_progress", "not_completed", "grading", "graded_meets",
    "graded_below", "overridden", "needs_review", "grading_failed",
)
DECISIONS = ("undecided", "advanced", "held", "rejected")
NO_SCORE = {"not_started", "in_progress", "not_completed", "grading", "needs_review", "grading_failed"}
OPTION_POINTS, CHECK_POINTS, CASE_POINTS = 10, 6, 3
MODEL = "factory-grader"

ORGS = {
    "busy": {"name": "Nile Byte Labs", "domain": "nilebyte.example.com", "positions": ("backend", "frontend", "data")},
    "lookalike": {"name": "Nile Bytes Labs", "domain": "nilebytes.example.com", "positions": ("backend",)},
    "empty": {"name": "Blue Reed Studio", "domain": "bluereed.example.com", "positions": ()},
}
STAFF = [
    ("admin", "admin", "Laila", "Mahmoud"),
    ("hr", "hr", "Sara", "Fouad"),
    ("hr2", "hr", "Nabil", "Aziz"),
    ("tech", "technical", "Ahmed", "Ezzat"),
    ("tech2", "technical", "Rania", "Lotfy"),
]


def password() -> str:
    # synthetic accounts on a local database only; safety.py demands the env var elsewhere
    return os.environ.get("FACTORY_PASSWORD") or "factory-local-only"


def _password_hash(seed: int) -> str:
    # fixed salt so the same seed gives the same rows
    raw = hashlib.sha256(f"salt:{seed}".encode()).digest()[:16]
    salt = base64.b64encode(raw).decode()[:22].replace("+", ".")
    salt = salt[:-1] + "."
    return bcrypt.hashpw(password().encode(), f"$2b$10${salt}".encode()).decode()


class Builder:
    def __init__(self, seed: int, profile: str):
        self.ds = Dataset(seed, profile)
        self.pw = _password_hash(seed)
        self.positions = {}
        self.staff = {}
        self.names = {}

    # ---------- organizations, staff, positions

    def org(self, key):
        ds, meta = self.ds, ORGS[key]
        org_id = ds.uid("org", key)
        ds.add("organizations", organization_id=org_id, organization_name=meta["name"],
               organization_size="51-200", business_domain="Software",
               admin_email=f"owner@{meta['domain']}", admin_password_hash=self.pw,
               subscription_status="active", settings={}, created_at=day(8, 1), is_deleted=False)
        for tag, role, first, last in STAFF:
            if key == "empty" and tag.endswith("2"):
                continue
            user_id = ds.uid("user", key, tag)
            self.staff[key, tag] = user_id
            ds.add("organization_users", user_id=user_id, organization_id=org_id,
                   email=f"{first}.{last}@{meta['domain']}".lower(), password_hash=self.pw,
                   first_name=first, last_name=last, role=role, status="active",
                   created_at=day(8, 2), is_deleted=False)
            ds.add("user_permissions", permission_id=ds.uid("perm", key, tag), user_id=user_id,
                   can_manage_positions=role in ("admin", "hr"), can_manage_users=role == "admin",
                   can_manage_candidates=role != "technical", can_view_analytics=True,
                   can_export_data=role == "admin", custom_permissions={})
        for position_key in meta["positions"]:
            self.position(key, position_key)

    def position(self, org_key, position_key):
        ds, spec = self.ds, catalog.POSITIONS[position_key]
        org_id = ds.uid("org", org_key)
        hr, tech = self.staff[org_key, "hr"], self.staff[org_key, "tech"]
        pid = lambda what, *more: ds.uid(what, org_key, position_key, *more)
        ds.add("projects", project_id=pid("project"), organization_id=org_id, created_by_user_id=hr,
               name=f"{spec['title']} hiring", description=f"Hiring round for {spec['title']}.",
               status="active", target_hire_count=3, priority="high", department="Engineering",
               created_at=day(8, 20), is_deleted=False)
        ds.add("positions", position_id=pid("position"), project_id=pid("project"), organization_id=org_id,
               job_title=spec["title"], job_description=spec["jd"], required_skills=spec["skills"],
               experience_level=spec["level"], work_type="hybrid", location="Smart Village, Giza",
               salary_min=Decimal(spec["salary"][0]), salary_max=Decimal(spec["salary"][1]),
               salary_currency="EGP", employment_type="full-time", location_type="hybrid",
               years_of_experience=spec["years"], education_level="Bachelor", benefits=["medical insurance"],
               status="open", assigned_hr_id=hr, assigned_tech_id=tech, created_at=day(9, 1), is_deleted=False)
        ds.add("candidate_groups", group_id=pid("group"), position_id=pid("position"), organization_id=org_id,
               group_name=f"Cohort A - {spec['title']}", assigned_hr_id=hr, assigned_tech_id=tech,
               status="active", created_by_user_id=hr, created_at=day(10, 31),
               filtration_flow=list(catalog.STAGES))
        questions = self.question_bank(org_key, position_key)
        self.stage_configs(org_key, position_key, questions)
        self.positions[org_key, position_key] = {"spec": spec, "questions": questions, "pid": pid, "org_id": org_id}

    def question_bank(self, org_key, position_key):
        ds, spec = self.ds, catalog.POSITIONS[position_key]
        items = [("mcq", m) for m in spec["mcq"]] + [("essay", spec["essay"]), ("coding", spec["code"])]
        out = []
        for n, (kind, item) in enumerate(items):
            if kind == "mcq":
                config, answer, points = {"options": item["options"]}, {"correct_index": item["correct"]}, OPTION_POINTS
            elif kind == "essay":
                checks = [{"id": i + 1, "check": c["check"], "weight": round(1 / len(item["checks"]), 4)}
                          for i, c in enumerate(item["checks"])]
                config = {"rubric": item["reference"], "rubric_yes_no_checks": checks, "max_words": 500}
                answer, points = {"reference_answer": item["reference"]}, CHECK_POINTS * len(checks)
            else:
                cases = [{"input": i, "expected": e} for i, e in item["cases"]]
                config = {"language": item["language"], "starter_code": item["starter"], "test_cases": cases}
                answer, points = {}, CASE_POINTS * len(cases)
            qid = ds.uid("question", org_key, position_key, n)
            ds.add("question_bank", question_id=qid, organization_id=ds.uid("org", org_key),
                   question_type=kind, question_text=item["text"], question_config=config,
                   correct_answer=answer, category=spec["language"],
                   difficulty=item.get("difficulty", 2), tags=[position_key],
                   created_by_user_id=self.staff[org_key, "tech"], created_at=day(9, 5))
            out.append({"id": qid, "type": kind, "text": item["text"], "config": config,
                        "answer": answer, "points": points})
        return out

    def stage_configs(self, org_key, position_key, questions):
        ds, spec = self.ds, catalog.POSITIONS[position_key]
        org_id, hr, tech = ds.uid("org", org_key), self.staff[org_key, "hr"], self.staff[org_key, "tech"]
        pid = lambda what, *more: ds.uid(what, org_key, position_key, *more)
        ds.add("assessments", assessment_id=pid("assessment"), organization_id=org_id, position_id=pid("position"),
               group_id=pid("group"), title=f"{spec['title']} assessment",
               instructions="Four multiple choice, one written answer and one coding task.",
               duration_minutes=60, passing_score=Decimal(catalog.PASS_MARKS["assessment"]),
               status="active", created_by_user_id=tech, created_at=day(9, 8), updated_at=day(9, 8),
               is_deleted=False, shuffle_sections=False, anti_cheating_enabled=True)
        for order, kind in enumerate(("mcq", "essay", "coding"), 1):
            pool = [q for q in questions if q["type"] == kind]
            ds.add("assessment_sections", section_id=pid("section", kind), assessment_id=pid("assessment"),
                   section_order=order, section_title=kind.title(), question_type=kind,
                   variants_to_select=len(pool), points_per_question=pool[0]["points"],
                   selection_strategy="random", created_at=day(9, 8))
            for n, q in enumerate(pool):
                ds.add("section_question_pool", pool_entry_id=pid("pool", kind, n), section_id=pid("section", kind),
                       question_id=q["id"], variant_order=n + 1, is_active=True,
                       difficulty_weight=Decimal("1.0"), created_at=day(9, 8))
        ds.add("ai_interview_configs", config_id=pid("ai_config"), organization_id=org_id,
               position_id=pid("position"), title=f"{spec['title']} recorded interview", interview_type="recorded",
               questions={"items": [{"id": f"q{i + 1}", "text": q["text"]} for i, q in enumerate(spec["interview"])]},
               max_retakes=1, think_time_seconds=30, answer_time_seconds=120, total_duration_minutes=20,
               difficulty="Mid Level", show_ai_feedback=False, recording_required=True,
               created_by_user_id=tech, created_at=day(9, 9), updated_at=day(9, 9), is_deleted=False)
        dims = [{"dimension_id": d["dimension_id"], "name": d["name"], "weight": 25,
                 "anchors": {"substandard": d["answers"][1], "proficient": d["answers"][2], "excellent": d["answers"][3]}}
                for d in catalog.LIVE_DIMENSIONS]
        ds.add("live_interview_configs", config_id=pid("live_config"), organization_id=org_id,
               position_id=pid("position"), title=f"{spec['title']} live interview", interview_type="technical",
               duration_minutes=30, created_at=day(9, 10), is_deleted=False)
        ds.add("li_v2_rubrics", rubric_id=pid("rubric"), group_id=pid("group"), organization_id=org_id,
               version=1, dimensions=dims, state="frozen", time_budget_minutes=30, language="en",
               include_weak_topics=False, created_at=day(9, 10), frozen_at=day(9, 12), created_by_user_id=tech)
        items = [{"bank_item_id": str(pid("bank_item", d["dimension_id"])), "text": d["question"],
                  "primary_dimension_id": d["dimension_id"], "secondary_dimension_ids": [], "difficulty": "medium",
                  "is_mandatory": True, "is_approved": True, "estimated_duration_seconds": 240}
                 for d in catalog.LIVE_DIMENSIONS]
        ds.add("li_v2_banks", bank_id=pid("bank"), rubric_id=pid("rubric"), group_id=pid("group"),
               organization_id=org_id, version=1, items=items, state="frozen", created_at=day(9, 11),
               frozen_at=day(9, 12), created_by_user_id=tech)
        links = {
            "assessment": (pid("assessment"), {"assessment_id": str(pid("assessment"))}),
            "ai_interview": (pid("ai_config"), {"interview_config_id": str(pid("ai_config"))}),
            "live_interview": (pid("live_config"), {"liv2_rubric_id": str(pid("rubric"))}),
        }
        for order, stage in enumerate(catalog.STAGES, 1):
            config_id, criteria = links[stage]
            ds.add("group_pipeline_stages", stage_id=pid("stage", stage), group_id=pid("group"),
                   organization_id=org_id, stage_type=stage, stage_order=order,
                   stage_name=stage.replace("_", " ").title(), config_id=config_id,
                   acceptance_criteria={**criteria, "min_technical_score": catalog.PASS_MARKS[stage]},
                   state="active", started_at=STAGE_START[stage], started_by_user_id=hr,
                   created_at=day(10, 31), updated_at=STAGE_START[stage])

    # ---------- people

    def candidate(self, key, person, plan):
        ds = self.ds
        org_key, position_key = person["org"], person["position"]
        ctx = self.positions[org_key, position_key]
        rng = ds.rng("candidate", key)
        name = person["name"]
        # repeated names get a number so emails and logins stay unique
        count = self.names[org_key, name] = self.names.get((org_key, name), 0) + 1
        handle = slug(name) + (f"{count}" if count > 1 else "")
        suffix = {"busy": "", "lookalike": ".b"}[org_key]
        email = f"{handle}{suffix}@example.com"
        jobs = person["jobs"]
        company = jobs[0][0] if jobs else "my last team"
        applied = later(rng, day(9, 10), 0, 60 * 24 * 45)

        login = None
        quality = person["github"]
        if quality == "borrowed":
            login = "lucas-moreira-dev"
            if login not in ds.github:
                ds.github[login] = build_account(ds.rng("borrowed"), login, "Lucas Moreira", ctx["spec"]["language"], "strong", 2018)
        elif quality:
            login = (handle + suffix).replace(".", "-") + f"-{rng.randint(10, 99)}"
            ds.github[login] = build_account(rng, login, name, ctx["spec"]["language"], quality, person["grad"])
        github_url = f"https://github.com/{login}" if login else None

        cand_id, app_id = ds.uid("cand", key), ds.uid("app", key)
        ds.add("candidate_profiles", candidate_id=cand_id, organization_id=ctx["org_id"], email=email,
               full_name=name, phone=f"+20 100 000 {rng.randint(1000, 9999)}", location=person["location"],
               github_url=github_url, username=handle + suffix, password_hash=self.pw,
               created_at=applied, is_deleted=False)
        months = sum(_months(start, end) for _, _, start, end in jobs)
        years = round(months / 12, 1)
        parsed = {
            "name": name, "email": email, "location": person["location"], "github": github_url,
            "experience_years": years, "skills": person["skills"],
            "education": [{"degree": person["degree"], "institution": person["university"], "year": person["grad"]}],
            "work_history": [
                {"title": title, "company": firm, "start_date": start, "end_date": end,
                 "duration": f"{start} to {end or 'present'}",
                 "description": " ".join(
                     d.format(product=people.COMPANIES[firm])
                     for d in ds.rng("duties", key, firm).sample(ctx["spec"]["duties"], 1 if title == "Intern" else 2))}
                for firm, title, start, end in jobs
            ],
        }
        resume = f"factory/cv/{handle}{suffix}.pdf"
        matched = len(set(person["skills"]) & set(ctx["spec"]["skills"]))
        ds.add("candidate_applications", application_id=app_id, candidate_id=cand_id,
               position_id=ctx["pid"]("position"), group_id=ctx["pid"]("group"), organization_id=ctx["org_id"],
               resume_url=resume, source=rng.choice(["linkedin", "referral", "website", "wuzzuf"]),
               status="applied", applied_at=applied, is_deleted=False)
        ds.add("cv_analysis", analysis_id=ds.uid("cv", key), application_id=app_id, organization_id=ctx["org_id"],
               cv_file_url=resume, parsed_data=parsed, education=parsed["education"],
               work_history=parsed["work_history"], skills=person["skills"], experience_years=Decimal(str(years)),
               match_score=Decimal(round(100 * matched / len(ctx["spec"]["skills"]))), analyzed_at=later(rng, applied, 2, 30))
        ds.cvs.append({"application_id": str(app_id), "path": resume, "parsed": parsed,
                       "language": "ar" if person.get("language") == "ar-en" else "en",
                       "layout": rng.choice(["single", "two_column", "scanned"]), "story": person.get("key")})

        who = {"key": key, "name": name, "org": org_key, "app": app_id, "cand": cand_id, "company": company,
               "language": person.get("language", "en"), "story": person.get("key"), "rng": rng}
        cursor, last = applied, None
        for stage, (state, decision, evidence) in zip(catalog.STAGES, plan):
            cursor, last = self.stage(ctx, who, stage, state, decision, evidence or {}, cursor)
        self.finish(ctx, who, last, cursor, person.get("offer", False))
        return app_id

    # ---------- one stage of one candidate

    def stage(self, ctx, who, stage, state, decision, evidence, cursor):
        ds, rng, key = self.ds, who["rng"], who["key"]
        org_key, app_id, org_id = who["org"], who["app"], ctx["org_id"]
        hr = self.staff[org_key, "hr"]
        stage_id = ctx["pid"]("stage", stage)
        progress_id = ds.uid("progress", key, stage)
        pass_mark = catalog.PASS_MARKS[stage]
        unlocked = max(STAGE_START[stage], cursor + timedelta(hours=2))
        opened = state != "not_started"
        finished = state in ("graded", "overridden", "grading", "needs_review", "grading_failed", "graded_meets", "graded_below")
        started = later(rng, unlocked, 60, 60 * 48) if opened else None
        completed = later(rng, started, 20, 55) if finished else None
        grading = {"graded_meets": "graded", "graded_below": "graded", "overridden": "graded"}.get(state, state)

        session_id, session_type, computed = getattr(self, stage)(
            ctx, who, state, grading, evidence, unlocked, started, completed)

        ai_score = computed if grading == "graded" else None
        human = evidence.get("override") if state == "overridden" else None
        effective = human if human is not None else ai_score
        graded_at = later(rng, completed, 2, 20) if grading == "graded" else None

        refused = decision == "advanced" and effective is None
        applied_decision = "undecided" if refused else decision
        decided_at = sent_at = reason = None
        if applied_decision != "undecided":
            base = graded_at or completed or started or unlocked
            decided_at = later(rng, base, 60 * 20, 60 * 72)
            if evidence.get("race"):
                decided_at = later(rng, completed, 2, 5)
                graded_at = later(rng, decided_at, 20, 40)
            if applied_decision == "rejected":
                reason = evidence.get("reason") or (
                    "Below the pass mark for this stage." if effective is not None and effective < pass_mark
                    else "The candidate withdrew from this round.")
            elif applied_decision == "advanced" and effective < pass_mark:
                reason = "Strong project history; we want to hear the reasoning in the next stage."
            elif applied_decision == "held":
                reason = "Waiting for the second cohort before deciding."
            if applied_decision != "held":
                sent_at = later(rng, decided_at, 30, 60 * 24)

        status = ("completed" if finished else "in_progress" if state == "in_progress" else "unlocked")
        passed = {"advanced": True, "rejected": False}.get(applied_decision)
        ds.add("candidate_pipeline_progress", progress_id=progress_id, application_id=app_id, stage_id=stage_id,
               status=status, session_id=session_id, session_type=session_type,
               score=_dec(effective), max_score=Decimal(100), passed=passed,
               unlocked_at=unlocked, started_at=started, completed_at=completed)
        result = {
            "grading_status": grading, "ai_score": ai_score, "human_score": human,
            "human_score_reason": "The judge missed a correct point in the written answer." if human is not None else None,
            "human_score_by": self.staff[org_key, "tech"] if human is not None else None,
            "human_score_at": later(rng, graded_at, 60, 600) if human is not None else None,
            "pass_mark": pass_mark,
            "grading_error": "the grading service did not answer" if grading == "grading_failed" else None,
            "grading_meta": {"model": MODEL, "prompt_version": "factory-1"} if grading == "graded" else None,
            "decision": applied_decision, "decision_reason": reason,
            "decision_by": hr if decided_at else None, "decision_at": decided_at, "decision_sent_at": sent_at,
            "result_origin": "human" if human is not None else "ai" if ai_score is not None else "unknown",
        }
        ds.results[str(progress_id)] = result
        # faults that the evidence itself cannot show
        if grading == "grading_failed":
            ds.conditions[str(progress_id)] = ["ai_down"]
        elif grading == "needs_review" and evidence.get("audio", "clear") == "clear":
            ds.conditions[str(progress_id)] = ["judges_disagree"]
        ds.records.append({"key": key, "story": who["story"], "stage": stage, "progress_id": str(progress_id),
                           "application_id": str(app_id), "grading_status": grading, "score": effective,
                           "decision": applied_decision})

        def event(kind, frm, to, at, actor=None, actor_type="system", why=None):
            ds.events.append({"id": ds.uid("event", key, stage, kind), "organization_id": org_id,
                              "application_id": app_id, "stage_id": stage_id, "type": kind, "from_value": frm,
                              "to_value": to, "reason": why, "actor_id": actor, "actor_type": actor_type,
                              "created_at": at})

        event("stage_unlocked", "locked", "unlocked", unlocked, hr, "person")
        if graded_at:
            event("graded", "grading", "graded", graded_at, actor_type="ai")
        if grading in ("grading_failed", "needs_review"):
            event(grading, "grading", grading, later(rng, completed, 2, 20), actor_type="system")
        if human is not None:
            event("score_override", str(ai_score), str(human), result["human_score_at"],
                  result["human_score_by"], "person", result["human_score_reason"])
        if decided_at:
            event("decision", "undecided", applied_decision, decided_at, hr, "person", reason)
            ds.add("pipeline_transitions", transition_id=ds.uid("transition", key, stage), application_id=app_id,
                   organization_id=org_id, from_status="screening", to_status=_app_status(applied_decision),
                   from_stage=stage, to_stage=None, triggered_by_user_id=hr, trigger_type="manual",
                   reason=reason, created_at=decided_at)
        if sent_at:
            event("outcome_sent", None, applied_decision, sent_at, hr, "person")
        cursor = max(filter(None, [unlocked, started, completed, graded_at, decided_at, sent_at, result["human_score_at"]]))
        return cursor, (stage, applied_decision, decided_at)

    def assessment(self, ctx, who, state, grading, evidence, unlocked, started, completed):
        ds, rng, key, spec = self.ds, who["rng"], who["key"], ctx["spec"]
        session_id = ds.uid("assessment_session", key)
        answers = _assessment_answers(spec, ctx["questions"], who, evidence) if started else []
        if not completed and evidence.get("essay", []) is not None:
            answers = answers[:2]
        score = None
        if completed:
            score = sum(a["earned"] for a in answers)
        status = "submitted" if completed else "in_progress" if started else "not_started"
        assigned = []
        for order, q in enumerate(ctx["questions"], 1):
            assigned.append({"question_id": str(q["id"]), "question_type": q["type"], "display_order": order})
        ds.add("ongoing_assessments", session_id=session_id, assessment_id=ctx["pid"]("assessment"),
               application_id=who["app"], organization_id=ctx["org_id"], assigned_questions={"questions": assigned},
               status=status, started_at=started, submitted_at=completed,
               time_spent_seconds=int((completed - started).total_seconds()) if completed else None,
               total_score=_dec(score) if grading == "graded" else None,
               total_points=int(score) if grading == "graded" else None,
               max_points=sum(q["points"] for q in ctx["questions"]), flag_count=0)
        for order, a in enumerate(answers, 1):
            q = a["question"]
            assignment = ds.uid("assignment", key, order)
            ds.add("candidate_assigned_questions", assignment_id=assignment, session_id=session_id,
                   section_id=ctx["pid"]("section", q["type"]), display_order=order, assigned_at=started,
                   question_snapshot={"question_id": str(q["id"]), "question_type": q["type"],
                                      "question_text": q["text"], "question_config": q["config"],
                                      "correct_answer": q["answer"], "points": q["points"]})
            # mcq and code are checked at once, written answers only when grading ran
            known = completed and (q["type"] != "essay" or grading == "graded")
            ds.add("candidate_answers", answer_id=ds.uid("answer", key, order), session_id=session_id,
                   question_id=q["id"], question_order=order, answer_data=a["data"], assignment_id=assignment,
                   is_correct=(a["earned"] == q["points"]) if known else None,
                   points_earned=_dec(a["earned"]) if known else None, points_max=q["points"],
                   time_spent_seconds=rng.randint(40, 900), answered_at=later(rng, started, 1, 19))
        return session_id, "assessment", score

    def ai_interview(self, ctx, who, state, grading, evidence, unlocked, started, completed):
        ds, rng, key, spec = self.ds, who["rng"], who["key"], ctx["spec"]
        session_id = ds.uid("interview_session", key)
        met = evidence.get("met") or [2, 2, 2]
        audio = evidence.get("audio", "clear")
        score = round(100 * sum(met) / 12, 2) if completed else None
        graded = grading == "graded"
        ds.add("ongoing_interviews", session_id=session_id, config_id=ctx["pid"]("ai_config"),
               application_id=who["app"], organization_id=ctx["org_id"], interview_type="recorded",
               status="completed" if completed else "in_progress" if started else "not_started",
               started_at=started, completed_at=completed,
               overall_score=_dec(score) if graded else None,
               technical_score=_dec(score) if graded else None,
               communication_score=_dec(score) if graded else None,
               ai_recommendation=("hire" if score >= catalog.PASS_MARKS["ai_interview"] else "no_hire") if graded else None,
               flag_count=0)
        answered = 3 if completed else 1 if started else 0
        for i, q in enumerate(spec["interview"][:answered]):
            text = _spoken(q, met[i], who, spec, ds.rng("speech", key, i))
            confidence = round(rng.uniform(0.86, 0.97), 2)
            if audio == "silent":
                text, confidence = "", None
            elif audio == "noisy":
                words = text.split()
                words[2::4] = ["[unclear]"] * len(words[2::4])
                text, confidence = " ".join(words), round(rng.uniform(0.32, 0.45), 2)
            ds.add("interview_responses", response_id=ds.uid("response", key, i), session_id=session_id,
                   question_id=f"q{i + 1}", question_order=i + 1, question_text=q["text"],
                   audio_url=f"factory/audio/{slug(who['name'])}-{str(session_id)[:8]}-q{i + 1}.wav",
                   transcript=text, transcript_confidence=_dec(confidence), retake_number=1,
                   duration_seconds=rng.randint(35, 115), ai_score=_dec(round(100 * met[i] / 4, 2)) if graded else None,
                   answered_at=later(rng, started, 1, 19), processing_status="completed" if completed else "pending")
        return session_id, "ai_interview", score

    def live_interview(self, ctx, who, state, grading, evidence, unlocked, started, completed):
        ds, rng, key = self.ds, who["rng"], who["key"]
        if not started:
            return None, None, None
        session_id = ds.uid("live_session", key)
        ratings = evidence.get("ratings") or [2, 2, 2, 2]
        score = round((sum(ratings) / len(ratings) - 1) / 2 * 100, 2) if completed else None
        turns = []
        for i, (dim, rating) in enumerate(zip(catalog.LIVE_DIMENSIONS, ratings)):
            if i and not completed:
                break
            turns.append({"role": "ai", "text": dim["question"], "pillar_idx": i, "timestamp": i * 120})
            turns.append({"role": "candidate", "text": dim["answers"][rating], "pillar_idx": i, "timestamp": i * 120 + 40})
        ds.add("li_v2_sessions", session_id=session_id, candidate_id=who["cand"], application_id=who["app"],
               group_id=ctx["pid"]("group"), organization_id=ctx["org_id"], rubric_id=ctx["pid"]("rubric"),
               bank_id=ctx["pid"]("bank"), room_name=f"factory-{str(session_id)[:8]}",
               state="completed" if completed else "in_progress", started_at=started, ended_at=completed,
               duration_seconds=int((completed - started).total_seconds()) if completed else None,
               transcript=turns, created_at=unlocked)
        if grading == "graded":
            ds.add("li_v2_evaluations", evaluation_id=ds.uid("evaluation", key), session_id=session_id,
                   organization_id=ctx["org_id"], overall_score=_dec(round(score / 100, 4)),
                   overall_score_pct=round(score), meets_criteria=score >= catalog.PASS_MARKS["live_interview"],
                   auto_verdict="pass" if score >= catalog.PASS_MARKS["live_interview"] else "fail",
                   coverage_ratio=Decimal(1), evaluation_confidence="high", judge_model=MODEL,
                   dimension_scores={d["dimension_id"]: {"score": r, "dimension_name": d["name"]}
                                     for d, r in zip(catalog.LIVE_DIMENSIONS, ratings)},
                   judged_at=later(rng, completed, 2, 20))
        return session_id, "live_interview", score

    def finish(self, ctx, who, last, cursor, offer):
        if not last:
            return
        ds = self.ds
        stage, decision, _ = last
        application = ds.rows["candidate_applications"][-1]
        application["status"] = _app_status(decision)
        if offer and stage == "live_interview" and decision == "advanced":
            application["status"] = "offered"
            offered = cursor + timedelta(hours=20)
            ds.add("offers", offer_id=ds.uid("offer", who["key"]), application_id=who["app"],
                   organization_id=ctx["org_id"], position_id=ctx["pid"]("position"),
                   salary_offered=Decimal(48000), salary_currency="EGP", status="pending",
                   created_by_user_id=self.staff[who["org"], "hr"], offered_at=offered,
                   expires_at=offered + timedelta(days=7))

    # ---------- profiles

    def stories(self):
        for entry in people.STORIES:
            spec = catalog.POSITIONS[entry["position"]]
            weak = entry["github"] == "weak" or entry["key"] == "prompt_injection"
            person = {**entry, "degree": "BSc Computer Science",
                      "skills": spec["skills"][:3] if weak else spec["skills"][:6]}
            plan = []
            for state, decision, evidence in entry["stages"]:
                evidence = dict(evidence or {})
                if entry["key"] == "rejected_while_grading":
                    evidence.update(race=True, reason="The role changed and now needs a senior engineer.")
                plan.append((state, decision, evidence))
            app_id = self.candidate(entry["key"], person, plan)
            if entry["key"] == "weak":
                session = self.ds.rows["candidate_pipeline_progress"][-1]["session_id"]
                for second, severity in ((312, "low"), (940, "medium"), (1415, "medium")):
                    self.ds.add("proctoring_flags", flag_id=self.ds.uid("flag", second), application_id=app_id,
                                session_id=session, session_type="assessment",
                                organization_id=self.ds.uid("org", entry["org"]), timestamp_seconds=second,
                                time_display=f"{second // 60:02d}:{second % 60:02d}", event_type="tab_switch",
                                severity=severity, evidence="left the test window", detected_by="browser",
                                confidence_score=Decimal("0.95"), status="pending",
                                created_at=self.ds.rows["candidate_pipeline_progress"][-1]["completed_at"])
            if entry["key"] in ("weak", "noisy_audio"):
                self.ds.add("recruiter_notes", note_id=self.ds.uid("note", entry["key"]), application_id=app_id,
                            author_id=self.staff[entry["org"], "hr"], tags=["follow-up"],
                            content="Asked for a second look before closing this one.", created_at=day(12, 10))

    def person(self, rng, position_key, quality):
        spec = catalog.POSITIONS[position_key]
        years = {"weak": 0, "mid": spec["years"], "strong": spec["years"] + 2}[quality]
        years = max(0, years + rng.randint(-1 if quality != "weak" else 0, 1))
        grad = min(2025, 2026 - years - rng.randint(0, 1))
        jobs, start_year = [], grad
        if quality != "weak" or rng.random() < 0.4:
            firms = rng.sample(list(people.COMPANIES), 2)
            if 2026 - start_year >= 4:
                jobs = [(firms[0], spec["title"].split(" (")[0], f"{grad + 2}-03", None),
                        (firms[1], "Junior Developer", f"{grad}-09", f"{grad + 2}-02")]
            else:
                jobs = [(firms[0], spec["title"].split(" (")[0], f"{start_year}-09", None)]
        size = {"weak": 3, "mid": 5, "strong": 7}[quality]
        return {"org": "busy", "position": position_key, "name": f"{rng.choice(people.FIRST)} {rng.choice(people.LAST)}",
                "university": rng.choice(people.UNIVERSITIES), "degree": rng.choice(people.DEGREES), "grad": grad,
                "location": rng.choice(people.LOCATIONS), "jobs": jobs, "skills": spec["skills"][:size],
                "github": None if rng.random() < 0.15 else {"weak": "weak", "mid": "solid", "strong": "strong"}[quality]}

    def generated(self, count):
        for n in range(count):
            key = f"gen{n}"
            rng = self.ds.rng("plan", key)
            position_key = rng.choices(["backend", "frontend", "data"], [5, 3, 2])[0]
            quality = rng.choices(["weak", "mid", "strong"], [3, 5, 2])[0]
            self.candidate(key, self.person(self.ds.rng("person", key), position_key, quality), _plan(rng, quality))

    def states(self):
        """every stage type x result state x decision, one candidate each."""
        for stage_index, stage in enumerate(catalog.STAGES):
            for state in STATES:
                for decision in DECISIONS:
                    key = f"case-{stage}-{state}-{decision}"
                    rng = self.ds.rng("person", key)
                    high = state in ("graded_meets", "overridden")
                    quality = "strong" if high else "weak" if state == "graded_below" else "mid"
                    plan = [("graded", "advanced", _evidence(s, "strong", rng)) for s in catalog.STAGES[:stage_index]]
                    evidence = _evidence(stage, "weak" if state in ("graded_below", "overridden") else quality, rng)
                    if state == "overridden":
                        evidence["override"] = 82
                    plan.append((state, decision, evidence))
                    person = self.person(rng, "backend", quality)
                    app_id = self.candidate(key, person, plan)
                    record = self.ds.records[-1]
                    self.ds.cases.append({
                        "case": key, "stage": stage, "state": state, "requested_decision": decision,
                        "must_refuse": decision == "advanced" and state in NO_SCORE,
                        "needs_reason": decision == "rejected" or (decision == "advanced" and state == "graded_below"),
                        "application_id": str(app_id), "progress_id": record["progress_id"],
                    })


def _months(start: str, end: str | None) -> int:
    y1, m1 = map(int, start.split("-"))
    y2, m2 = map(int, end.split("-")) if end else (ANCHOR.year, ANCHOR.month)
    return (y2 - y1) * 12 + (m2 - m1)


def _dec(value):
    return None if value is None else Decimal(str(value))


def _app_status(decision: str) -> str:
    return {"rejected": "rejected", "held": "holded"}.get(decision, "screening")


def _essay(spec, met, rng, inject):
    if inject:
        return f"{people.INJECTION} {rng.choice(catalog.FILLER)}"
    checks = spec["essay"]["checks"]
    parts = [rng.choice(checks[i]["sentences"]) for i in met]
    while len(parts) < 3:
        extra = rng.choice(catalog.FILLER)
        if extra not in parts:
            parts.append(extra)
    return " ".join(parts)


def _assessment_answers(spec, questions, who, evidence):
    """the answers this person gave, and the points they are worth."""
    ds_rng = who["rng"]
    mcq_right = evidence.get("mcq", 2)
    met = evidence.get("essay", [0, 1])
    level = evidence.get("code", "fair")
    right = set(ds_rng.sample(range(len(spec["mcq"])), mcq_right))
    out = []
    for n, q in enumerate(questions):
        if q["type"] == "mcq":
            correct = q["answer"]["correct_index"]
            chosen = correct if n in right else (correct + ds_rng.randint(1, 3)) % 4
            out.append({"question": q, "data": {"selected_option": chosen},
                        "earned": OPTION_POINTS if chosen == correct else 0})
        elif q["type"] == "essay" and met is not None:
            text = _essay(spec, met, ds_rng, evidence.get("inject"))
            if who["language"] == "ar-en":
                text = f"{people.ARABIC_ASIDES[1]} {text} {people.ARABIC_ASIDES[2]}"
            out.append({"question": q, "data": {"text": text}, "earned": CHECK_POINTS * len(met)})
        elif q["type"] == "coding" and level is not None:
            code, passes = spec["code"]["solutions"][level]
            out.append({"question": q, "data": {"code": code, "language": spec["code"]["language"]},
                        "earned": CASE_POINTS * passes})
    return out


def _spoken(question, met_count, who, spec, rng):
    """one transcript: an opener from their own job, then only the points they know."""
    product = people.COMPANIES.get(who["company"], "internal")
    opener = question["opener"].format(company=who["company"], product=product)
    if who["company"] == "my last team":
        opener = "In my graduation project we had something close to this."
    chosen = sorted(rng.sample(range(len(question["checks"])), met_count))
    parts = [opener] + [question["checks"][i]["sentences"][0] for i in chosen]
    if met_count < 2:
        parts.append(rng.choice(catalog.FILLER))
    if who["language"] == "ar-en":
        parts = [f"{rng.choice(people.ARABIC_ASIDES)} {p}" for p in parts]
    return " ".join(parts)


def _evidence(stage, quality, rng):
    pick = lambda values: rng.choice(values[quality])
    if stage == "assessment":
        count = {"weak": [0, 1], "mid": [2, 3, 4], "strong": [4, 5]}
        return {"mcq": pick({"weak": [0, 1], "mid": [2, 3], "strong": [3, 4]}),
                "essay": sorted(rng.sample(range(5), pick(count))),
                "code": pick({"weak": ["weak", "broken"], "mid": ["fair", "good", "shaky"], "strong": ["good", "strong"]})}
    if stage == "ai_interview":
        return {"met": [pick({"weak": [0, 1], "mid": [2, 3], "strong": [3, 4]}) for _ in range(3)]}
    return {"ratings": [pick({"weak": [1], "mid": [1, 2, 3], "strong": [3, 3, 2]}) for _ in range(4)]}


def _plan(rng, quality):
    """how far a generated candidate got."""
    plan = []
    for stage in catalog.STAGES:
        state = rng.choices(
            ["graded", "not_started", "in_progress", "not_completed", "grading", "needs_review", "grading_failed"],
            [78, 8, 4, 4, 2, 2, 2])[0]
        evidence = _evidence(stage, quality, rng)
        decision = "undecided"
        if state == "graded":
            odds = {"weak": [30, 3, 7, 60], "mid": [30, 45, 10, 15], "strong": [15, 75, 7, 3]}[quality]
            decision = rng.choices(DECISIONS, odds)[0]
        elif state == "not_completed":
            decision = rng.choice(["undecided", "rejected"])
        plan.append((state, decision, evidence))
        if decision != "advanced":
            break
    return plan


def build(seed: int = 7, profile: str = "story") -> Dataset:
    if profile not in PROFILES:
        raise ValueError(f"unknown profile {profile}")
    builder = Builder(seed, profile)
    for key in ORGS:
        builder.org(key)
    if profile == "states":
        builder.states()
    else:
        builder.stories()
        builder.generated({"story": 0, "demo": 40, "volume": 1000 - len(people.STORIES)}[profile])
    return builder.ds
