from __future__ import annotations
import asyncio
from datetime import datetime
from typing import List
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select, delete, and_, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.actor import person_id
from app.core.exceptions import NotFoundException
from app.models import (
    Position,
    QuestionBank,
    QuestionBankFavorite,
    QuestionBankVersion,
    SectionQuestionPool,
    User,
)
from app.services import question_ai, question_generation
from app.services.grading import store
from app.services.question_checks import (
    blocking,
    check_question,
    correct_indices,
    normalize_cases,
)
from app.schemas.questions import QuestionBankCreateRequest, QuestionBankResponseItem

QUESTION_TYPE_DISPLAY_MAP = {
    'mcq': 'Multiple Choice',
    'essay': 'Essay',
    'coding': 'Code',
    'code': 'Code',
}


def _normalize_question_type(value: str | None) -> str:
    normalized = str(value or '').strip().lower()

    if normalized in {'mcq', 'multiple choice', 'multiple-choice', 'multiplechoice', 'true/false', 'true false'}:
        return 'mcq'

    if normalized in {'essay', 'open ended', 'open-ended', 'open ended question', 'long answer', 'descriptive'}:
        return 'essay'

    if normalized in {'code', 'coding', 'programming'}:
        return 'coding'

    return 'essay'

class QuestionService:
    def __init__(self, session: AsyncSession, current_user: User):
        self.session = session
        self.user = current_user
        self.org_id = current_user.organization_id

    async def get_question_bank(self) -> List[QuestionBankResponseItem]:
        """
        Fetch all available base questions for the organization.
        Filters out soft-deleted and non-base questions.
        """
        from sqlalchemy import or_
        q = (
            select(QuestionBank)
            .where(
                QuestionBank.organization_id == self.org_id,
                QuestionBank.is_base_question == True,
                QuestionBank.is_deleted == False,
                or_(QuestionBank.source == None, QuestionBank.source != "github_analysis"),
            )
            .order_by(QuestionBank.created_at.desc())
        )
        res = await self.session.execute(q)
        questions = res.scalars().all()

        if not questions:
            return []

        # Fetch Favorites for current user
        q_favs = select(QuestionBankFavorite.question_id).where(
            QuestionBankFavorite.user_id == self.user.id
        )
        favs_res = await self.session.execute(q_favs)
        favorite_ids = set(favs_res.scalars().all())

        return [self._to_item(qb, qb.id in favorite_ids) for qb in questions]

    @staticmethod
    def _correct_for_form(qb: QuestionBank, config: dict):
        found = correct_indices(qb.correct_answer)
        if not found:
            return None
        return found if config.get("multiple_correct") else found[0]

    def _to_item(self, qb: QuestionBank, favorite: bool = False) -> QuestionBankResponseItem:
        diff_map = {1: "Easy", 2: "Medium", 3: "Hard"}
        type_map = QUESTION_TYPE_DISPLAY_MAP
        config = qb.question_config or {}
        diff_str = diff_map.get(qb.difficulty, "Medium")
        type_str = type_map.get(_normalize_question_type(qb.question_type), "Essay")

        raw_options = config.get("options")
        processed_options = []
        if raw_options and isinstance(raw_options, list):
            for opt in raw_options:
                if isinstance(opt, dict):
                    processed_options.append(opt.get("text", str(opt)))
                else:
                    processed_options.append(str(opt))
        else:
            processed_options = raw_options if raw_options is not None else []

        return QuestionBankResponseItem(
                id=qb.id,
                text=qb.question_text,
                category=qb.category or "Uncategorized",
                difficulty=diff_str,
                type=type_str,
                tags=qb.tags or [],
                usageCount=qb.usage_count,
                avgScore=0,  # Could aggregate from CandidateAnswer if needed
                createdAt=qb.created_at.strftime("%Y-%m-%d"),
                createdBy="You" if qb.created_by_user_id == self.user.id else "System",
                status=qb.status,
                warnings=qb.checks or [],
                version=qb.version,
                isFavorite=favorite,

                # Form specific settings from processed options
                options=processed_options,
                correctAnswer=self._correct_for_form(qb, config),
                multipleCorrect=config.get("multiple_correct", False),
                explanation=config.get("explanation"),
                codeLanguage=config.get("language"),
                codeTemplate=config.get("code_template"),
                testCases=config.get("test_cases"),
                timeLimit=config.get("time_limit"),
                memoryLimit=config.get("memory_limit"),
                starterCode=config.get("starter_code"),
                functionName=config.get("function_name"),
                inputFormat=config.get("input_format"),
                outputFormat=config.get("output_format"),
                examples=config.get("examples"),
                constraints=([config["constraints"]] if isinstance(config.get("constraints"), str) else config.get("constraints")),
                topics=([config["topics"]] if isinstance(config.get("topics"), str) else config.get("topics")),
                referenceAnswerCode=(config.get("reference_solution") or (
                    (qb.correct_answer or {}).get("reference_solution")
                )),
                maxWords=config.get("max_words"),
                expectedKeywords=([config["expected_keywords"]] if isinstance(config.get("expected_keywords"), str) else config.get("expected_keywords")),
                rubric=config.get("rubric"),
                evidence=config.get("evidence"),
                referenceAnswer=config.get("reference_answer"),
                rubricYesNoChecks=config.get("rubric_yes_no_checks"),
                needsReview=config.get("needs_review"),
                criticScore=config.get("critic_score"),
                criticWeightedScore=config.get("critic_weighted_score"),
                criticFeedback=config.get("critic_feedback"),
                criticChecks=config.get("critic_checks"),
                retryCount=config.get("retry_count"),
                importType=config.get("import_type"),
                importJobId=config.get("import_job_id"),
                sourceFilename=config.get("source_filename")
            )

    @staticmethod
    def _columns(data: QuestionBankCreateRequest) -> dict:
        # Convert frontend difficulty string payload to DB Int
        diff_map = {"Easy": 1, "Medium": 2, "Hard": 3}
        diff_int = diff_map.get(data.difficulty, 2)

        # Normalize type
        q_type = _normalize_question_type(data.type)

        config = {}
        correct_answer = None

        # Shared metadata fields used by review/approval workflows.
        config["evidence"] = data.evidence
        config["reference_answer"] = data.referenceAnswer
        config["rubric_yes_no_checks"] = data.rubricYesNoChecks
        config["needs_review"] = data.needsReview
        config["critic_score"] = data.criticScore
        config["critic_weighted_score"] = data.criticWeightedScore
        config["critic_feedback"] = data.criticFeedback
        config["critic_checks"] = data.criticChecks
        config["retry_count"] = data.retryCount

        if q_type == "mcq":
            config["options"] = data.options
            config["multiple_correct"] = data.multipleCorrect
            config["explanation"] = data.explanation
            if data.correctAnswer is not None:
                correct_answer = {"answer": data.correctAnswer}
        elif q_type == "coding":
            config["language"] = data.codeLanguage
            config["code_template"] = data.codeTemplate
            config["test_cases"] = normalize_cases(data.testCases)
            config["time_limit"] = data.timeLimit
            config["memory_limit"] = data.memoryLimit
            # NEW
            config["starter_code"] = data.starterCode
            config["function_name"] = data.functionName
            config["input_format"] = data.inputFormat
            config["output_format"] = data.outputFormat
            config["examples"] = data.examples
            config["constraints"] = data.constraints
            config["topics"] = data.topics
            if data.referenceAnswerCode:
                correct_answer = {"reference_solution": data.referenceAnswerCode}
        elif q_type == "essay":
            config["max_words"] = data.maxWords
            config["expected_keywords"] = data.expectedKeywords
            config["rubric"] = data.rubric

        return {
            "question_type": q_type,
            "question_text": data.text,
            "question_config": config,
            "correct_answer": correct_answer,
            "category": (data.category or "Uncategorized")[:50],
            "difficulty": diff_int,
            "tags": data.tags or [],
        }

    async def _bank_texts(self, exclude: UUID | None = None) -> list[str]:
        query = select(QuestionBank.question_text).where(
            QuestionBank.organization_id == self.org_id,
            QuestionBank.is_deleted == False,
            QuestionBank.is_base_question == True,
        )
        if exclude:
            query = query.where(QuestionBank.id != exclude)
        return list((await self.session.execute(query)).scalars().all())

    async def check_columns(self, columns: dict, exclude: UUID | None = None) -> list[dict]:
        texts = await self._bank_texts(exclude)
        # the runner and the text comparison block, keep them off the loop
        return await asyncio.to_thread(
            check_question,
            columns["question_type"],
            columns["question_text"],
            columns["question_config"],
            columns["correct_answer"],
            texts,
        )

    async def _get(self, question_id: UUID, lock: bool = False) -> QuestionBank:
        query = select(QuestionBank).where(
            QuestionBank.id == question_id,
            QuestionBank.organization_id == self.org_id,
            QuestionBank.is_deleted == False,
        )
        if lock:
            query = query.with_for_update()
        question = (await self.session.execute(query)).scalars().first()
        if not question:
            raise NotFoundException("Question not found")
        return question

    def keep_version(self, qb: QuestionBank) -> None:
        self.session.add(
            QuestionBankVersion(
                question_id=qb.id,
                version=qb.version,
                created_by_user_id=person_id(self.user),
                snapshot={
                    "question_type": qb.question_type,
                    "question_text": qb.question_text,
                    "question_config": qb.question_config,
                    "correct_answer": qb.correct_answer,
                    "category": qb.category,
                    "difficulty": qb.difficulty,
                    "tags": qb.tags,
                    "status": qb.status,
                },
            )
        )
        qb.version += 1
        qb.updated_at = datetime.utcnow()

    async def _mark_approved(self, qb: QuestionBank) -> None:
        qb.status = "approved"
        qb.approved_by_user_id = person_id(self.user)
        qb.approved_at = datetime.utcnow()
        if _normalize_question_type(qb.question_type) == "essay":
            # the same approval covers the checks the graders use
            checks = [
                {"text": c.get("check"), "weight": c.get("weight") or 1}
                for c in (qb.question_config or {}).get("rubric_yes_no_checks") or []
            ]
            await store.approve(self.session, self.org_id, qb.question_text, checks, person_id(self.user))

    async def create_question(self, data: QuestionBankCreateRequest) -> QuestionBankResponseItem:
        """
        A question written by the recruiter. It is approved unless a check blocks it.
        """
        columns = self._columns(data)
        new_question = QuestionBank(
            organization_id=self.org_id,
            points=10,
            created_by_user_id=person_id(self.user),
            is_base_question=True,
            is_deleted=False,
            **columns,
        )
        new_question.checks = await self.check_columns(columns)
        if blocking(new_question.checks):
            new_question.status = "draft"
        else:
            await self._mark_approved(new_question)

        self.session.add(new_question)
        await self.session.commit()
        await self.session.refresh(new_question)
        return self._to_item(new_question)

    async def update_question(self, question_id: UUID, data: QuestionBankCreateRequest) -> QuestionBankResponseItem:
        """
        Edit in place and keep the old content as a version.
        """
        qb = await self._get(question_id, lock=True)
        columns = self._columns(data)
        # fields the editors do not send stay as they were
        kept = dict(qb.question_config or {})
        kept.update({k: v for k, v in columns["question_config"].items() if v is not None})
        columns["question_config"] = kept
        if columns["correct_answer"] is None:
            columns["correct_answer"] = qb.correct_answer

        checks = await self.check_columns(columns, exclude=qb.id)
        if qb.status == "approved" and blocking(checks):
            raise HTTPException(
                status_code=422,
                detail=" ".join(i["message"] for i in blocking(checks)),
            )
        self.keep_version(qb)
        for name, value in columns.items():
            setattr(qb, name, value)
        qb.checks = checks
        if qb.status != "approved":
            qb.status = "reviewed"
        self.session.add(qb)
        await self.session.commit()
        return self._to_item(qb)

    async def approve_question(self, question_id: UUID) -> QuestionBankResponseItem:
        qb = await self._get(question_id, lock=True)
        columns = {
            "question_type": qb.question_type,
            "question_text": qb.question_text,
            "question_config": qb.question_config or {},
            "correct_answer": qb.correct_answer,
        }
        # run again, keeping what the critic said at generation time
        critic = [i for i in qb.checks or [] if str(i.get("code", "")).startswith("critic")]
        qb.checks = await self.check_columns(columns, exclude=qb.id) + critic
        errors = blocking(qb.checks)
        if not errors:
            await self._mark_approved(qb)
        self.session.add(qb)
        await self.session.commit()
        if errors:
            raise HTTPException(status_code=422, detail=" ".join(i["message"] for i in errors))
        return self._to_item(qb)

    async def regenerate_question(self, question_id: UUID, note: str) -> QuestionBankResponseItem:
        qb = await self._get(question_id, lock=True)
        if qb.status == "approved":
            used = await self.session.execute(
                select(SectionQuestionPool.id).where(SectionQuestionPool.question_id == qb.id).limit(1)
            )
            if used.first():
                raise HTTPException(
                    status_code=409,
                    detail="This question is used in an assessment. Edit it, or create a new one.",
                )
        config = qb.question_config or {}
        kind = _normalize_question_type(qb.question_type)
        cell = {
            "skill": config.get("skill") or qb.category or "General",
            "level": {1: "Easy", 2: "Medium", 3: "Hard"}.get(qb.difficulty, "Medium"),
            "type": kind,
            "language": config.get("language") or "English",
        }
        texts = await self._bank_texts(exclude=qb.id)
        previous = {"text": qb.question_text, **config}
        try:
            row = await asyncio.to_thread(
                question_generation.generate_row, cell, {}, self.org_id, [], note, previous
            )
        except question_ai.QuestionAIError as exc:
            raise HTTPException(status_code=502, detail=f"Regeneration failed: {exc}")
        checks = await asyncio.to_thread(question_generation.review, row, texts, self.org_id)

        self.keep_version(qb)
        qb.question_text = row["question_text"]
        qb.question_config = row["question_config"]
        qb.correct_answer = row["correct_answer"]
        qb.checks = checks
        qb.status = "draft"
        qb.approved_by_user_id = None
        qb.approved_at = None
        self.session.add(qb)
        await self.session.commit()
        return self._to_item(qb)

    async def get_position(self, position_id: UUID) -> Position:
        position = (
            await self.session.execute(
                select(Position).where(
                    Position.id == position_id,
                    Position.organization_id == self.org_id,
                )
            )
        ).scalars().first()
        if not position:
            raise NotFoundException("Position not found")
        return position

    async def toggle_favorite(self, question_id: UUID) -> bool:
        """
        Toggles the favorite status for a question for the current user.
        Returns the new state. True if favorited, False if unfavorited.
        """
        # Verify question exists and is base
        q = await self.session.execute(
            select(QuestionBank).where(
                QuestionBank.id == question_id,
                QuestionBank.organization_id == self.org_id,
                QuestionBank.is_deleted == False
            )
        )
        q_bank = q.scalars().first()
        if not q_bank:
            raise NotFoundException("Question not found")

        # Check existing favorite
        fav_q = await self.session.execute(
            select(QuestionBankFavorite).where(
                QuestionBankFavorite.question_id == question_id,
                QuestionBankFavorite.user_id == self.user.id
            )
        )
        fav = fav_q.scalars().first()

        if fav:
            # Delete if exists
            await self.session.delete(fav)
            await self.session.commit()
            return False
        else:
            if person_id(self.user) is None:
                raise HTTPException(status_code=403, detail="The organization account cannot save favorites")
            new_fav = QuestionBankFavorite(
                question_id=question_id,
                user_id=self.user.id
            )
            self.session.add(new_fav)
            await self.session.commit()
            return True

    async def delete_question(self, question_id: UUID) -> None:
        """
        Soft deletes a question from the bank.
        """
        q = await self.session.execute(
            select(QuestionBank).where(
                QuestionBank.id == question_id,
                QuestionBank.organization_id == self.org_id
            )
        )
        qb = q.scalars().first()
        if not qb:
            raise NotFoundException("Question not found")

        qb.is_deleted = True
        self.session.add(qb)
        await self.session.commit()

    async def generate_variant(self, question_id: UUID) -> QuestionBankResponseItem:
        """
        Create a text-only variant of a coding question.
        Keeps test_cases, starter_code, function_name, constraints identical.
        Rewrites question_text and examples via LLM.
        """
        import json
        import re as re_mod
        from pathlib import Path
        from app.integrations.llm import get_llm
        from app.core.config import settings
        from app.core.exceptions import BadRequestException

        result = await self.session.execute(
            select(QuestionBank).where(
                QuestionBank.id == question_id,
                QuestionBank.organization_id == self.org_id,
                QuestionBank.is_deleted == False,
            )
        )
        original = result.scalar_one_or_none()
        if not original:
            raise NotFoundException("Question not found")
        if original.question_type != "coding":
            raise BadRequestException("Variant generation only supported for coding questions")

        # Find the prompt template
        prompt_path = (
            Path(__file__).parent.parent.parent.parent.parent
            / "ai-service" / "prompts" / "llm" / "coding_variant.md"
        )
        if prompt_path.exists():
            template = prompt_path.read_text(encoding="utf-8")
        else:
            template = (
                "Rewrite this coding question in a different real-world domain framing, "
                "keeping the same algorithm and test cases. "
                "Original: {{ORIGINAL_QUESTION_TEXT}}\nExamples: {{ORIGINAL_EXAMPLES_JSON}}\n"
                "Return JSON with questionText and examples."
            )

        orig_config = original.question_config or {}
        orig_examples = orig_config.get("examples", [])
        prompt = template.replace("{{ORIGINAL_QUESTION_TEXT}}", original.question_text)
        prompt = prompt.replace("{{ORIGINAL_EXAMPLES_JSON}}", json.dumps(orig_examples, ensure_ascii=False))

        provider = (settings.HELPER_PRIMARY_PROVIDER or "ollama").strip().lower()
        model = (settings.HELPER_PRIMARY_MODEL or "gemini-3-flash-preview:cloud").strip()
        llm = get_llm(provider, model=model, task="question_generation")
        response = await llm.ainvoke(prompt)
        content = getattr(response, "content", "")

        json_match = re_mod.search(r'\{.*\}', content, re_mod.DOTALL)
        llm_payload = {}
        if json_match:
            try:
                llm_payload = json.loads(json_match.group())
            except json.JSONDecodeError:
                pass

        variant_text = llm_payload.get("questionText") or f"[Variant] {original.question_text[:100]}"
        variant_examples = llm_payload.get("examples") or orig_examples

        new_config = {**orig_config, "examples": variant_examples}

        variant = QuestionBank(
            organization_id=self.org_id,
            question_type="coding",
            question_text=variant_text,
            question_config=new_config,
            correct_answer=original.correct_answer,
            category=original.category,
            difficulty=original.difficulty,
            tags=original.tags,
            points=original.points,
            created_by_user_id=person_id(self.user),
            is_base_question=False,
            parent_question_id=original.id,
            source=original.source,
            is_deleted=False,
            status="draft",
        )
        self.session.add(variant)
        await self.session.commit()
        await self.session.refresh(variant)

        diff_map = {1: "Easy", 2: "Medium", 3: "Hard"}
        cfg = variant.question_config or {}
        return QuestionBankResponseItem(
            id=variant.id,
            text=variant.question_text,
            category=variant.category or "Uncategorized",
            difficulty=diff_map.get(variant.difficulty, "Medium"),
            type="Code",
            tags=variant.tags or [],
            usageCount=0,
            avgScore=0,
            createdAt=variant.created_at.strftime("%Y-%m-%d"),
            createdBy="You",
            isFavorite=False,
            starterCode=cfg.get("starter_code"),
            functionName=cfg.get("function_name"),
            inputFormat=cfg.get("input_format"),
            outputFormat=cfg.get("output_format"),
            examples=cfg.get("examples"),
            constraints=cfg.get("constraints"),
            topics=cfg.get("topics"),
            testCases=cfg.get("test_cases"),
            timeLimit=cfg.get("time_limit"),
        )
