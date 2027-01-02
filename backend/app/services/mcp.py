"""
Compact, organization scoped reads for the mcp server, and the pending actions
it prepares. Only listed fields leave here: no answers, tests, file urls or secrets.
"""
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, or_
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core.exceptions import BadRequestException, ConflictException, NotFoundException
from app.models import (
    CandidateApplication,
    CandidateGroup,
    CandidateProfile,
    CandidateStageProgress,
    CVAnalysis,
    GitHubAnalysis,
    GroupStageConfig,
    McpPendingAction,
    Position,
    User,
)
from app.schemas.group import CandidateNoteCreate
from app.services.group import GroupService
from app.services.recruiter import RecruiterService


class McpService:
    def __init__(self, session: AsyncSession, user: User):
        self.session = session
        self.user = user
        self.org_id = user.organization_id

    async def _all(self, query) -> list:
        return list((await self.session.execute(query)).all())

    async def _stages(self, group_ids: list[UUID]) -> dict[UUID, list[dict]]:
        stages: dict[UUID, list[dict]] = {}
        if not group_ids:
            return stages
        result = await self.session.execute(
            select(GroupStageConfig)
            .where(GroupStageConfig.group_id.in_(group_ids), GroupStageConfig.organization_id == self.org_id)
            .order_by(GroupStageConfig.stage_order)
        )
        for s in result.scalars().all():
            stages.setdefault(s.group_id, []).append(
                {"stage": s.stage_type, "name": s.stage_name, "state": s.state}
            )
        return stages

    async def positions(self, status: str | None, skip: int, limit: int) -> list[dict]:
        # list_positions keeps the role rules of the portal
        positions = await RecruiterService(self.session, self.user).list_positions(
            status=status, skip=skip, limit=limit
        )
        ids = [UUID(str(p["id"])) for p in positions]
        groups = []
        if ids:
            result = await self.session.execute(
                select(CandidateGroup).where(
                    CandidateGroup.position_id.in_(ids),
                    CandidateGroup.organization_id == self.org_id,
                    CandidateGroup.status.notin_(["archived", "deleted"]),
                )
            )
            groups = result.scalars().all()
        stages = await self._stages([g.id for g in groups])
        return [
            {
                "position_id": str(p["id"]),
                "title": p["job_title"],
                "status": p.get("status"),
                "groups": [
                    {"group_id": str(g.id), "name": g.group_name, "stages": stages.get(g.id, [])}
                    for g in groups
                    if str(g.position_id) == str(p["id"])
                ],
            }
            for p in positions
        ]

    async def group(self, group_id: UUID) -> dict:
        group = await GroupService(self.session, self.user)._get_group(group_id)
        count = await self.session.execute(
            select(func.count(CandidateApplication.id)).where(
                CandidateApplication.group_id == group.id,
                CandidateApplication.organization_id == self.org_id,
                CandidateApplication.is_deleted == False,  # noqa: E712
            )
        )
        return {
            "group_id": str(group.id),
            "name": group.group_name,
            "position_id": str(group.position_id),
            "applications": count.scalar() or 0,
            "stages": (await self._stages([group.id])).get(group.id, []),
        }

    async def attention(self, skip: int, limit: int) -> dict:
        """groups the caller is responsible for that have a started stage, and their waiting actions"""
        started = select(GroupStageConfig.group_id).where(
            GroupStageConfig.organization_id == self.org_id, GroupStageConfig.state != "not_started"
        )
        query = (
            select(CandidateGroup, Position.job_title)
            .join(Position, CandidateGroup.position_id == Position.id)
            .where(
                CandidateGroup.organization_id == self.org_id,
                CandidateGroup.status.notin_(["archived", "deleted"]),
                CandidateGroup.id.in_(started),
            )
            .order_by(CandidateGroup.created_at.desc())
            .offset(skip)
            .limit(limit + 1)
        )
        if self.user.role != "admin":
            column = "assigned_tech_id" if self.user.role == "technical" else "assigned_hr_id"
            query = query.where(
                or_(getattr(CandidateGroup, column) == self.user.id, getattr(Position, column) == self.user.id)
            )
        rows = await self._all(query)
        page = rows[:limit]
        stages = await self._stages([g.id for g, _ in page])
        pending = await self.pending_actions()
        return {
            "groups": [
                {
                    "group_id": str(g.id),
                    "name": g.group_name,
                    "position": title,
                    "stages": [s for s in stages.get(g.id, []) if s["state"] != "not_started"],
                }
                for g, title in page
            ],
            "has_more": len(rows) > limit,
            "actions_waiting_for_confirmation": len(pending),
        }

    async def candidate(self, candidate_id: UUID) -> dict:
        profile = (
            await self.session.execute(
                select(CandidateProfile).where(
                    CandidateProfile.id == candidate_id,
                    CandidateProfile.organization_id == self.org_id,
                    CandidateProfile.is_deleted == False,  # noqa: E712
                )
            )
        ).scalars().first()
        if not profile:
            raise NotFoundException("Candidate not found")

        rows = await self._all(
            select(CandidateApplication, Position.job_title, CVAnalysis.match_score,
                   CVAnalysis.experience_years, CVAnalysis.skills)
            .outerjoin(Position, CandidateApplication.position_id == Position.id)
            .outerjoin(CVAnalysis, CVAnalysis.application_id == CandidateApplication.id)
            .where(
                CandidateApplication.candidate_id == candidate_id,
                CandidateApplication.organization_id == self.org_id,
                CandidateApplication.is_deleted == False,  # noqa: E712
            )
            .order_by(CandidateApplication.applied_at.desc())
        )
        progress: dict[UUID, list[dict]] = {}
        if rows:
            for application_id, stage, status in await self._all(
                select(CandidateStageProgress.application_id, GroupStageConfig.stage_type,
                       CandidateStageProgress.status)
                .join(GroupStageConfig, CandidateStageProgress.stage_id == GroupStageConfig.stage_id)
                .where(
                    CandidateStageProgress.application_id.in_([r[0].id for r in rows]),
                    GroupStageConfig.organization_id == self.org_id,
                )
                .order_by(GroupStageConfig.stage_order)
            ):
                progress.setdefault(application_id, []).append({"stage": stage, "status": status})

        github = (
            await self.session.execute(
                select(GitHubAnalysis).where(
                    GitHubAnalysis.candidate_id == candidate_id,
                    GitHubAnalysis.organization_id == self.org_id,
                )
            )
        ).scalars().first()

        return {
            "candidate_id": str(profile.id),
            "name": profile.full_name,
            "github_url": profile.github_url,
            "applications": [
                {
                    "application_id": str(a.id),
                    "position": title,
                    "group_id": str(a.group_id) if a.group_id else None,
                    "status": a.status,
                    "cv_match_score": float(match) if match is not None else None,
                    "experience_years": float(years) if years is not None else None,
                    "skills": skills or [],
                    "stages": progress.get(a.id, []),
                }
                for a, title, match, years, skills in rows
            ],
            "github": github
            and {
                "username": github.github_username,
                "languages": list(github.top_languages or {}),
                "ai_score": (github.analysis_data or {}).get("overall_github_score"),
                "analyzed_at": github.analyzed_at.isoformat() if github.analyzed_at else None,
            },
        }

    # pending actions

    async def _application(self, application_id: UUID, group_id: UUID | None = None) -> None:
        query = select(CandidateApplication.id).where(
            CandidateApplication.id == application_id,
            CandidateApplication.organization_id == self.org_id,
            CandidateApplication.is_deleted == False,  # noqa: E712
        )
        if group_id:
            query = query.where(CandidateApplication.group_id == group_id)
        if not (await self.session.execute(query)).first():
            raise NotFoundException("Application not found")

    async def _add(self, kind: str, payload: dict) -> McpPendingAction:
        action = McpPendingAction(
            organization_id=self.org_id, user_id=self.user.id, kind=kind, payload=payload
        )
        self.session.add(action)
        await self.session.commit()
        return action

    async def draft_note(self, application_id: UUID, content: str) -> McpPendingAction:
        if self.user.id == self.org_id:
            # notes are written by members, the organization login is not one
            raise BadRequestException("The organization account cannot write notes")
        await self._application(application_id)
        return await self._add("note", {"application_id": str(application_id), "content": content})

    async def prepare_decision(
        self, group_id: UUID, stage: str, application_ids: list[UUID], decision: str, reason: str | None
    ) -> McpPendingAction:
        await GroupService(self.session, self.user)._get_group(group_id)
        if stage not in [s["stage"] for s in (await self._stages([group_id])).get(group_id, [])]:
            raise BadRequestException("This group has no such stage")
        if decision == "rejected" and not (reason or "").strip():
            raise BadRequestException("A rejection needs a reason")
        for application_id in application_ids:
            await self._application(application_id, group_id)
        return await self._add(
            "decision",
            {
                "group_id": str(group_id),
                "stage": stage,
                "application_ids": [str(i) for i in application_ids],
                "decision": decision,
                "reason": reason,
            },
        )

    async def pending_actions(self) -> list[McpPendingAction]:
        result = await self.session.execute(
            select(McpPendingAction)
            .where(
                McpPendingAction.organization_id == self.org_id,
                McpPendingAction.user_id == self.user.id,
                McpPendingAction.status == "pending",
            )
            .order_by(McpPendingAction.created_at.desc())
        )
        return list(result.scalars().all())

    async def names(self, actions: list[McpPendingAction]) -> dict[str, str]:
        """application id to candidate name, so the person sees who an action is about"""
        ids = set()
        for a in actions:
            ids.update(a.payload.get("application_ids") or [a.payload.get("application_id")])
        if not ids:
            return {}
        rows = await self._all(
            select(CandidateApplication.id, CandidateProfile.full_name)
            .join(CandidateProfile, CandidateApplication.candidate_id == CandidateProfile.id)
            .where(
                CandidateApplication.id.in_([UUID(i) for i in ids]),
                CandidateApplication.organization_id == self.org_id,
            )
        )
        return {str(i): name for i, name in rows}

    async def resolve(self, action_id: UUID, status: str) -> None:
        """confirm or discard. a confirmed decision was already applied by the portal
        through the results api; a confirmed note is saved here."""
        action = (
            await self.session.execute(
                select(McpPendingAction)
                .where(
                    McpPendingAction.id == action_id,
                    McpPendingAction.organization_id == self.org_id,
                    McpPendingAction.user_id == self.user.id,
                )
                .with_for_update()
            )
        ).scalars().first()
        if not action:
            raise NotFoundException("Action not found")
        if action.status != "pending":
            raise ConflictException("This action was already handled")
        action.status = status
        action.resolved_at = datetime.utcnow()
        self.session.add(action)
        if status == "confirmed" and action.kind == "note":
            # saves the note and commits both together
            await GroupService(self.session, self.user).add_candidate_note(
                CandidateNoteCreate(
                    application_id=UUID(action.payload["application_id"]),
                    content=action.payload["content"],
                )
            )
        else:
            await self.session.commit()
