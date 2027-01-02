from uuid import UUID
from uuid import uuid4
import zipfile
import io
import os
import json
from datetime import datetime, timezone
from fastapi import HTTPException
from sqlmodel.ext.asyncio.session import AsyncSession
from sqlmodel import select
from sqlalchemy import text

from app.core.exceptions import NotFoundException
from app.core.media import sign_media
from app.models import CandidateProfile, CandidateApplication, User, Position, CVAnalysis, GitHubAnalysis, QAGProcessingJob
from app.schemas import CandidateCreate, CandidateUpdate, ApplicationCreate, CandidateResponse, CandidateUploadResponse
from app.core.security import hash_password
from app.services.email import EmailService
from app.services.results import effective_score
from app.services.prescore import PreScoreService
import secrets
import string

class CandidateService:
    def __init__(self, session: AsyncSession, organization_id: UUID):
        self.session = session
        self.organization_id = organization_id

    async def _generate_username(self) -> str:
        """Generate a unique 10-character username of random lowercase letters and digits."""
        import random
        chars = string.ascii_lowercase + string.digits
        for _ in range(20):  # max retries
            username = ''.join(random.choice(chars) for _ in range(10))
            # Check uniqueness across all candidates (global unique)
            result = await self.session.execute(
                select(CandidateProfile).where(CandidateProfile.username == username)
            )
            if not result.scalar_one_or_none():
                return username
        # Extremely unlikely fallback
        return ''.join(random.choice(chars) for _ in range(10))

    # Profile operations
    async def create_profile(self, data: CandidateCreate, position_id: UUID | None = None) -> CandidateProfile:
        # Position-aware email duplicate check
        if position_id:
            from app.models import CandidateApplication
            # Check if this email already has an application for the SAME position
            dup_query = (
                select(CandidateApplication)
                .join(CandidateProfile, CandidateApplication.candidate_id == CandidateProfile.id)
                .where(
                    CandidateProfile.email == data.email,
                    CandidateProfile.organization_id == self.organization_id,
                    CandidateApplication.position_id == position_id,
                    CandidateApplication.is_deleted == False,
                )
            )
            dup_result = await self.session.execute(dup_query)
            if dup_result.scalar_one_or_none():
                # Same email + same position → return existing profile
                existing_query = select(CandidateProfile).where(
                    CandidateProfile.organization_id == self.organization_id,
                    CandidateProfile.email == data.email,
                )
                existing_result = await self.session.execute(existing_query)
                return existing_result.scalar_one()
        else:
            # Legacy behavior: check if email exists in org (no position context)
            query = select(CandidateProfile).where(
                CandidateProfile.organization_id == self.organization_id,
                CandidateProfile.email == data.email
            )
            result = await self.session.execute(query)
            existing = result.scalar_one_or_none()
            if existing:
                return existing

        # Generate a temporary password
        alphabet = string.ascii_letters + string.digits + "!@#$%^&*"
        temp_password = ''.join(secrets.choice(alphabet) for i in range(12))

        from sqlalchemy.exc import IntegrityError
        for _ in range(5):
            username = await self._generate_username()
            candidate = CandidateProfile(
                organization_id=self.organization_id,
                password_hash=hash_password(temp_password),
                username=username,
                **data.model_dump()
            )
            self.session.add(candidate)
            try:
                await self.session.commit()
                await self.session.refresh(candidate)
                break
            except IntegrityError:
                await self.session.rollback()
                candidate = None
        if candidate is None:
            raise RuntimeError("Failed to generate a unique username after retries")

        # Send welcome email with the temporary password and username
        try:
            await EmailService.send_welcome_email(
                email=candidate.email,
                name=candidate.full_name,
                role="Candidate",
                temp_password=temp_password,
                username=username,
            )
        except Exception as e:
            print(f"Failed to send welcome email to {candidate.email}: {e}")

        return candidate

    async def list_profiles(self, skip: int = 0, limit: int = 50) -> list[CandidateProfile]:
        query = select(CandidateProfile).where(
            CandidateProfile.organization_id == self.organization_id
        ).offset(skip).limit(limit)
        result = await self.session.execute(query)
        return result.scalars().all()

    async def get_profile(self, candidate_id: UUID) -> CandidateResponse:
        from app.models import CVAnalysis, GitHubAnalysis, CandidateStageProgress, Position, Project, Assessment, AIInterviewConfig, CandidateGroup, OngoingAssessment, CandidateAssignedQuestion
        from sqlalchemy import func

        # 1. Fetch base profile
        query = select(CandidateProfile).where(
            CandidateProfile.id == candidate_id,
            CandidateProfile.organization_id == self.organization_id,
        )
        result = await self.session.execute(query)
        profile = result.scalar_one_or_none()
        if not profile:
            return None

        # 2. Fetch latest application for this organization
        app_query = (
            select(CandidateApplication, Position, Project)
            .join(Position, CandidateApplication.position_id == Position.id)
            .join(Project, Position.project_id == Project.id)
            .where(
                CandidateApplication.candidate_id == candidate_id,
                CandidateApplication.organization_id == self.organization_id,
                CandidateApplication.is_deleted == False
            )
            .order_by(CandidateApplication.applied_at.desc())
            .limit(1)
        )
        app_result = await self.session.execute(app_query)
        app_row = app_result.first()

        cv_data = None
        pipeline_status = {
            "groupAssignment": {"status": "completed" if app_row and app_row[0].group_id else "not-started"},
            "assessment": {"status": "not-started"},
            "aiInterview": {"status": "not-started"},
            "liveInterview": {"status": "not-started"},
            "finalDecision": {"status": "completed" if app_row and app_row[0].status in ["hired", "rejected"] else "not-started"}
        }
        assessment_data = None
        interview_data = None
        github_stats = {
            "publicRepos": 0,
            "totalStars": 0,
            "followers": 0,
            "contributionsLastYear": 0,
            "languages": [],
            "topRepos": [],
        }
        github_analysis = {
            "summary": "",
            "archetypes": [],
            "assessment": None,
            "questions": [],
            "audit": [],
            "contributionStats": None,
            "repoSelection": None,
            "metricSources": None,
            "repoConfidence": None,
            "dataFreshness": None,
            "questionDelivery": None,
            "assignedQuestionStats": None,
        }
        github_personalization = {
            "source": "none",
            "keywords": [],
            "matched_topics": [],
        }

        def _to_int(value, default: int = 0) -> int:
            try:
                return int(value)
            except Exception:
                return default
        
        # New: Detailed scores
        scores = {
            "overall": 0.0,
            "assessment": 0.0,
            "aiInterview": 0.0,
            "github": 0.0
        }
        candidate_title = "Software Engineer" # Default fallback

        work_history = []
        project_history = []
        education_history = []
        resume_summary = ""
        tech_skills = {
            "frontend": [],
            "backend": [],
            "devops": [],
        }
        certifications = []

        if app_row:
            app, pos, proj = app_row
            
            # Fetch CV Analysis
            cv_query = select(CVAnalysis).where(CVAnalysis.application_id == app.id)
            cv_res = await self.session.execute(cv_query)
            cv = cv_res.scalar_one_or_none()
            if cv:
                cv_data = cv
                parsed = cv.parsed_data or {}
                github_profile = cv.github_profile or parsed.get("github_profile") or {}

                summary_candidates = [
                    parsed.get("summary"),
                    parsed.get("professional_summary"),
                    parsed.get("profile_summary"),
                ]
                for candidate_summary in summary_candidates:
                    if isinstance(candidate_summary, str) and candidate_summary.strip():
                        resume_summary = candidate_summary.strip()
                        break

                profile_part = github_profile.get("profile") if isinstance(github_profile, dict) else {}
                stats_part = github_profile.get("stats") if isinstance(github_profile, dict) else {}
                repos_part = github_profile.get("top_repos") if isinstance(github_profile, dict) else []
                langs_part = github_profile.get("languages") if isinstance(github_profile, dict) else []

                if isinstance(profile_part, dict):
                    github_stats["publicRepos"] = _to_int(profile_part.get("public_repos") or profile_part.get("publicRepos") or github_stats["publicRepos"], github_stats["publicRepos"])
                    github_stats["followers"] = _to_int(profile_part.get("followers") or github_stats["followers"], github_stats["followers"])

                if isinstance(stats_part, dict):
                    github_stats["totalStars"] = _to_int(stats_part.get("total_stars") or stats_part.get("totalStars") or github_stats["totalStars"], github_stats["totalStars"])
                    github_stats["contributionsLastYear"] = _to_int(stats_part.get("contributions_last_year") or stats_part.get("contributionsLastYear") or github_stats["contributionsLastYear"], github_stats["contributionsLastYear"])

                if isinstance(langs_part, list):
                    github_stats["languages"] = langs_part

                if isinstance(repos_part, list):
                    github_stats["topRepos"] = repos_part

                if isinstance(github_profile, dict):
                    extracted_keywords = github_profile.get("keywords") or []
                    matched_topics = github_profile.get("matched_topics") or []
                    github_personalization = {
                        "source": "cv_analysis.github_profile",
                        "keywords": extracted_keywords if isinstance(extracted_keywords, list) else [],
                        "matched_topics": matched_topics if isinstance(matched_topics, list) else [],
                    }
                
                # Extract Title
                exp_list = parsed.get("work_experience", [])
                if exp_list and len(exp_list) > 0 and isinstance(exp_list[0], dict):
                    candidate_title = exp_list[0].get("job_title") or exp_list[0].get("title") or candidate_title

                skill_entries = parsed.get("skills", [])
                if isinstance(skill_entries, list):
                    for entry in skill_entries:
                        if isinstance(entry, dict):
                            skill_name = str(entry.get("skill_name") or entry.get("name") or "").strip()
                            category = str(entry.get("category") or "").strip().lower()
                        else:
                            skill_name = str(entry).strip()
                            category = ""

                        if not skill_name:
                            continue

                        if category in {"frontend", "front-end", "front end", "ui", "web"}:
                            tech_skills["frontend"].append(skill_name)
                        elif category in {"backend", "back-end", "back end", "api", "server"}:
                            tech_skills["backend"].append(skill_name)
                        elif category in {"devops", "infra", "infrastructure", "cloud", "platform"}:
                            tech_skills["devops"].append(skill_name)
                        else:
                            lowered = skill_name.lower()
                            if any(token in lowered for token in ["react", "vue", "angular", "html", "css", "tailwind", "javascript", "typescript"]):
                                tech_skills["frontend"].append(skill_name)
                            elif any(token in lowered for token in ["python", "java", "spring", "node", "fastapi", "django", "flask", "sql", "postgres", "mysql", "mongodb", "go", "c#", "dotnet"]):
                                tech_skills["backend"].append(skill_name)
                            elif any(token in lowered for token in ["docker", "kubernetes", "aws", "azure", "gcp", "terraform", "jenkins", "ci", "cd", "linux"]):
                                tech_skills["devops"].append(skill_name)

                cert_entries = parsed.get("certifications", [])
                if isinstance(cert_entries, list):
                    for cert in cert_entries:
                        if isinstance(cert, dict):
                            cert_name = str(cert.get("name") or cert.get("title") or "").strip()
                        else:
                            cert_name = str(cert).strip()
                        if cert_name:
                            certifications.append(cert_name)

                # Populate workHistory
                from app.schemas.candidate import JobExperience
                for job in exp_list:
                    if isinstance(job, dict):
                        work_history.append(JobExperience(
                            title=str(job.get("job_title") or job.get("title") or "Unknown Title"),
                            company=str(job.get("company") or job.get("organization") or "Unknown Company"),
                            duration=str(job.get("duration") or job.get("dates") or "N/A"),
                            description=str(job.get("description") or job.get("responsibilities") or "No description provided")
                        ))

                # Populate projects separately from work experience.
                from app.schemas.candidate import CandidateProject
                project_list = parsed.get("projects", [])
                if isinstance(project_list, list):
                    for project in project_list:
                        if not isinstance(project, dict):
                            continue

                        name = str(project.get("name") or project.get("title") or "").strip()
                        if not name:
                            continue

                        technologies_raw = project.get("technologies")
                        technologies: list[str] = []
                        if isinstance(technologies_raw, list):
                            technologies = [str(t).strip() for t in technologies_raw if str(t).strip()]

                        start_date = str(project.get("start_date") or "").strip()
                        end_date = str(project.get("end_date") or "").strip()
                        duration = "N/A"
                        if start_date and end_date:
                            duration = f"{start_date} - {end_date}"
                        elif start_date:
                            duration = f"{start_date} - Present"
                        elif end_date:
                            duration = end_date

                        project_history.append(
                            CandidateProject(
                                name=name,
                                description=str(project.get("description") or "No description provided").strip(),
                                technologies=technologies,
                                duration=duration,
                                url=str(project.get("url") or "").strip() or None,
                            )
                        )
                
                # Populate education
                from app.schemas.candidate import Education
                edu_list = parsed.get("education", [])
                for edu in edu_list:
                    if isinstance(edu, dict):
                        education_history.append(Education(
                            degree=str(edu.get("degree") or edu.get("qualification") or "Unknown Degree"),
                            school=str(edu.get("institution") or edu.get("university") or edu.get("school") or "Unknown School"),
                            year=str(edu.get("year") or edu.get("dates") or "N/A")
                        ))

            gh_query = select(GitHubAnalysis).where(
                GitHubAnalysis.candidate_id == candidate_id,
                GitHubAnalysis.organization_id == self.organization_id,
            )
            gh_res = await self.session.execute(gh_query)
            gh = gh_res.scalar_one_or_none()
            if gh:
                if gh.repo_count is not None:
                    github_stats["publicRepos"] = _to_int(gh.repo_count, github_stats["publicRepos"])

                if gh.top_languages and isinstance(gh.top_languages, dict):
                    total = sum(float(v or 0) for v in gh.top_languages.values()) or 1.0
                    language_rows = []
                    palette = ["#3178c6", "#f59e0b", "#10b981", "#ef4444", "#8b5cf6", "#14b8a6"]
                    for idx, (name, value) in enumerate(sorted(gh.top_languages.items(), key=lambda item: float(item[1] or 0), reverse=True)[:6]):
                        pct = round((float(value or 0) / total) * 100, 1)
                        language_rows.append({"name": name, "percentage": pct, "color": palette[idx % len(palette)]})
                    github_stats["languages"] = language_rows

                analysis_data = gh.analysis_data or {}
                if isinstance(analysis_data, dict):
                    synthesis = analysis_data.get("synthesis") if isinstance(analysis_data.get("synthesis"), dict) else {}
                    question_review = analysis_data.get("question_review") if isinstance(analysis_data.get("question_review"), dict) else {}
                    reviewed_questions = question_review.get("questions") if isinstance(question_review.get("questions"), list) else []
                    synthesis_questions = synthesis.get("questions") if isinstance(synthesis.get("questions"), list) else []
                    resolved_questions = reviewed_questions or synthesis_questions
                    github_analysis = {
                        "summary": synthesis.get("executive_summary") or analysis_data.get("summary") or "",
                        "archetypes": synthesis.get("archetypes") or analysis_data.get("archetypes") or [],
                        "assessment": synthesis.get("assessment") or analysis_data.get("assessment") or None,
                        "questions": resolved_questions or analysis_data.get("questions") or [],
                        "audit": analysis_data.get("audit") or [],
                        "contributionStats": analysis_data.get("contribution_stats") if isinstance(analysis_data.get("contribution_stats"), dict) else None,
                        "recentActivity": analysis_data.get("recent_activity") if isinstance(analysis_data.get("recent_activity"), list) else [],
                        "qualityIndicators": analysis_data.get("quality_indicators") if isinstance(analysis_data.get("quality_indicators"), dict) else None,
                        "overallScore": analysis_data.get("overall_github_score"),
                        "repoSelection": analysis_data.get("tournament") if isinstance(analysis_data.get("tournament"), dict) else None,
                        "metricSources": analysis_data.get("metric_sources") if isinstance(analysis_data.get("metric_sources"), dict) else None,
                        "repoConfidence": analysis_data.get("repo_confidence") if isinstance(analysis_data.get("repo_confidence"), dict) else None,
                        "dataFreshness": analysis_data.get("data_freshness") if isinstance(analysis_data.get("data_freshness"), dict) else None,
                        "questionDelivery": analysis_data.get("question_delivery") if isinstance(analysis_data.get("question_delivery"), dict) else None,
                        "questionReview": question_review,
                        "assignedQuestionStats": None,
                    }

                    overall_from_analysis = analysis_data.get("overall_github_score")
                    if overall_from_analysis is not None:
                        try:
                            scores["github"] = round(float(overall_from_analysis), 1)
                        except Exception:
                            pass

                    top_repos = analysis_data.get("top_repositories") or analysis_data.get("topRepos")
                    if isinstance(top_repos, list):
                        github_stats["topRepos"] = top_repos

                    profile_obj = analysis_data.get("profile") or {}
                    if isinstance(profile_obj, dict):
                        github_stats["followers"] = _to_int(profile_obj.get("followers") or github_stats["followers"], github_stats["followers"])
                        github_stats["publicRepos"] = _to_int(profile_obj.get("public_repos") or profile_obj.get("publicRepos") or github_stats["publicRepos"], github_stats["publicRepos"])

                github_personalization = {
                    "source": "github_analysis",
                    "keywords": github_personalization.get("keywords", []),
                    "matched_topics": github_personalization.get("matched_topics", []),
                }

                # Fallback score when synthesis overall is absent.
                if scores["github"] <= 0:
                    contribution_score = gh.contribution_score if gh and gh.contribution_score is not None else 0
                    code_quality_score = gh.code_quality_score if gh and gh.code_quality_score is not None else 0
                    if contribution_score or code_quality_score:
                        scores["github"] = round((float(contribution_score) + float(code_quality_score)) / 2.0, 1)

            latest_assessment_res = await self.session.execute(
                select(OngoingAssessment)
                .where(OngoingAssessment.application_id == app.id)
                .order_by(OngoingAssessment.started_at.desc())
                .limit(1)
            )
            latest_assessment = latest_assessment_res.scalar_one_or_none()
            if latest_assessment:
                assigned_res = await self.session.execute(
                    select(CandidateAssignedQuestion)
                    .where(CandidateAssignedQuestion.session_id == latest_assessment.id)
                )
                assigned_rows = assigned_res.scalars().all()
                github_assigned_count = 0
                github_assigned_questions = []
                for row in assigned_rows:
                    snapshot = row.question_snapshot if isinstance(row.question_snapshot, dict) else {}
                    ctx = snapshot.get("assignment_context") if isinstance(snapshot.get("assignment_context"), dict) else {}
                    qcfg = snapshot.get("question_config") if isinstance(snapshot.get("question_config"), dict) else {}
                    selection_strategy = str(ctx.get("selection_strategy") or "").strip().lower()
                    source_tag = str(qcfg.get("source") or "").strip().lower()
                    is_github_assigned = selection_strategy == "github_analysis" or source_tag == "github_analysis"

                    if is_github_assigned:
                        source_file = str(qcfg.get("source_file") or "").strip()
                        repository_name = ""
                        if source_file:
                            normalized = source_file.replace("\\", "/")
                            parts = [p for p in normalized.split("/") if p]
                            if len(parts) >= 2 and parts[0].lower() != "src":
                                repository_name = parts[0]

                        github_assigned_count += 1
                        github_assigned_questions.append(
                            {
                                "assignmentId": str(row.id),
                                "order": int(row.display_order or 0),
                                "questionId": str(snapshot.get("question_id") or ""),
                                "questionType": str(snapshot.get("question_type") or "essay"),
                                "questionText": str(snapshot.get("question_text") or ""),
                                "points": int(snapshot.get("points") or 10),
                                "sourceFile": source_file,
                                "repositoryName": repository_name,
                            }
                        )

                github_assigned_questions.sort(key=lambda item: item.get("order", 0))

                github_analysis["assignedQuestionStats"] = {
                    "sessionId": str(latest_assessment.id),
                    "assessmentStatus": latest_assessment.status,
                    "totalAssigned": len(assigned_rows),
                    "githubAssigned": github_assigned_count,
                    "githubQuestions": github_assigned_questions,
                }
            else:
                # Fallback: expose synthesized GitHub questions even before assessment starts,
                # so recruiter profile can preview candidate-specific GitHub-inspired prompts.
                synthesis_questions = []
                if isinstance(github_analysis, dict):
                    raw_questions = github_analysis.get("questions")
                    if isinstance(raw_questions, list):
                        synthesis_questions = raw_questions

                preview_questions = []
                for idx, q in enumerate(synthesis_questions, start=1):
                    if not isinstance(q, dict):
                        continue
                    question_text = str(q.get("question") or q.get("question_text") or "").strip()
                    if not question_text:
                        continue
                    question_type = str(q.get("question_type") or q.get("type") or "essay").strip().lower() or "essay"
                    if question_type not in {"mcq", "essay", "coding"}:
                        question_type = "essay"
                    source_file = str(q.get("source_file") or "").strip()
                    repository_name = ""
                    if source_file:
                        normalized = source_file.replace("\\", "/")
                        parts = [p for p in normalized.split("/") if p]
                        if len(parts) >= 2 and parts[0].lower() != "src":
                            repository_name = parts[0]

                    preview_questions.append(
                        {
                            "assignmentId": f"github-suggested-{idx}",
                            "order": idx,
                            "questionId": str(q.get("question_id") or f"github-suggested-{idx}"),
                            "questionType": question_type,
                            "questionText": question_text,
                            "points": int(q.get("points") or 10),
                            "sourceFile": source_file,
                            "repositoryName": repository_name,
                            "referenceAnswer": str(q.get("reference_answer") or q.get("referenceAnswer") or "").strip(),
                            "rubric": str(q.get("rubric") or "").strip(),
                            "rubricYesNoChecks": q.get("rubric_yes_no_checks") if isinstance(q.get("rubric_yes_no_checks"), list) else [],
                            "selectionReason": str(q.get("selection_reason") or "").strip(),
                            "jdRelation": str(q.get("jd_relation") or "").strip(),
                            "evidence": str(q.get("evidence") or "").strip(),
                            "referenceAnswer": str(q.get("reference_answer") or q.get("referenceAnswer") or "").strip(),
                            "rubric": str(q.get("rubric") or "").strip(),
                            "rubricYesNoChecks": q.get("rubric_yes_no_checks") if isinstance(q.get("rubric_yes_no_checks"), list) else [],
                            "selectionReason": str(q.get("selection_reason") or "").strip(),
                            "jdRelation": str(q.get("jd_relation") or "").strip(),
                            "evidence": str(q.get("evidence") or "").strip(),
                        }
                    )

                github_analysis["assignedQuestionStats"] = {
                    "sessionId": None,
                    "assessmentStatus": "not_started",
                    "totalAssigned": len(preview_questions),
                    "githubAssigned": len(preview_questions),
                    "githubQuestions": preview_questions,
                }

            # Fetch pipeline stage names from GroupStageConfig (filtration_flow removed from model)
            filtration_flow = None
            if app.group_id:
                from app.models import GroupStageConfig
                sc_res = await self.session.execute(
                    select(GroupStageConfig.stage_type)
                    .where(
                        GroupStageConfig.group_id == app.group_id,
                        GroupStageConfig.state != "inactive"
                    )
                    .order_by(GroupStageConfig.stage_order)
                )
                stage_types = sc_res.scalars().all()
                if stage_types:
                    filtration_flow = list(stage_types)

            # Fetch Progress
            progress_query = select(CandidateStageProgress).where(CandidateStageProgress.application_id == app.id)
            progress_res = await self.session.execute(progress_query)
            progresses = progress_res.scalars().all()
            for p in progresses:
                # Map to pipelineStatus (simplified mapping)
                if p.session_type == "assessment":
                    pipeline_status["assessment"]["status"] = p.status
                    # Store completion info for later use
                    scores["assessment"] = effective_score(p) or 0.0
                elif p.session_type == "ai_interview":
                    pipeline_status["aiInterview"]["status"] = p.status
                    # Store AI interview score even if not completed
                    scores["aiInterview"] = effective_score(p) or 0.0
                elif p.session_type == "live_interview":
                    pipeline_status["liveInterview"]["status"] = p.status
                    if p.session_id:
                        pipeline_status["liveInterview"]["sessionId"] = str(p.session_id)

        # Calculate Overall
        active_scores = [v for k, v in scores.items() if v > 0]
        scores["overall"] = round(sum(active_scores) / len(active_scores), 1) if active_scores else 0.0

        # Create Response
        from app.schemas.candidate import CandidateScores
        response = CandidateResponse.model_validate(profile)
        response.name = profile.full_name
        response.avatar_url = profile.avatar_url
        response.title = candidate_title
        response.scores = CandidateScores(**scores)
        response.workHistory = work_history
        response.projects = project_history
        response.education = education_history
        if 'filtration_flow' in locals() and filtration_flow is not None:
             response.filtrationFlow = filtration_flow
        
        response.groupAssigned = bool(app_row and app_row[0].group_id)
        response.groupId = app.group_id if app_row else None
        response.applicationId = app.id if app_row else None
        response.resumeUrl = sign_media(app.resume_url) if app_row else None

        if app_row and app.group_id:
            group_res = await self.session.execute(
                select(CandidateGroup.group_name).where(CandidateGroup.id == app.group_id)
            )
            response.groupName = group_res.scalar_one_or_none()
        
        if cv_data:
            response.skills = cv_data.skills or []
            response.experience = float(cv_data.experience_years or 0.0)

            # Ensure resume tab has complete parsed CV content.
            if not resume_summary and work_history:
                resume_summary = str(work_history[0].description or "").strip()
            if not resume_summary:
                resume_summary = f"Candidate profile for {profile.full_name}."

            if not tech_skills["frontend"] and not tech_skills["backend"] and not tech_skills["devops"]:
                for skill in response.skills:
                    lowered = str(skill).lower()
                    if any(token in lowered for token in ["react", "vue", "angular", "html", "css", "tailwind", "javascript", "typescript"]):
                        tech_skills["frontend"].append(skill)
                    elif any(token in lowered for token in ["docker", "kubernetes", "aws", "azure", "gcp", "terraform", "jenkins", "ci", "cd", "linux"]):
                        tech_skills["devops"].append(skill)
                    else:
                        tech_skills["backend"].append(skill)

            response.resumeSummary = resume_summary
            response.techSkills = {
                "frontend": list(dict.fromkeys(tech_skills["frontend"])),
                "backend": list(dict.fromkeys(tech_skills["backend"])),
                "devops": list(dict.fromkeys(tech_skills["devops"])),
            }
            response.certifications = list(dict.fromkeys(certifications))

        # Fetch assessment questions with answers
        from app.models import OngoingAssessment, CandidateAnswer, CandidateAssignedQuestion
        if app_row:
            app = app_row[0]
            
            # Get latest assessment session
            latest_assessment = await self.session.execute(
                select(OngoingAssessment)
                .where(
                    OngoingAssessment.application_id == app.id,
                    OngoingAssessment.started_at.isnot(None)
                )
                .order_by(OngoingAssessment.started_at.desc())
                .limit(1)
            )
            latest_assessment_session = latest_assessment.scalar_one_or_none()
            
            if latest_assessment_session:
                # Update assessment status based on session status
                if latest_assessment_session.status in {"submitted", "completed"}:
                    pipeline_status["assessment"]["status"] = "completed"
                    pipeline_status["assessment"]["completedAt"] = latest_assessment_session.submitted_at.isoformat() if latest_assessment_session.submitted_at else None
                elif latest_assessment_session.status == "in_progress":
                    pipeline_status["assessment"]["status"] = "in-progress"
                
                # Fetch ALL assigned questions for the session (ordered)
                all_assigned_res = await self.session.execute(
                    select(CandidateAssignedQuestion)
                    .where(CandidateAssignedQuestion.session_id == latest_assessment_session.id)
                    .order_by(CandidateAssignedQuestion.display_order)
                )
                all_assigned = all_assigned_res.scalars().all()

                # Fetch answers and build lookup by assignment_id
                answers_query = await self.session.execute(
                    select(CandidateAnswer)
                    .where(CandidateAnswer.session_id == latest_assessment_session.id)
                )
                answer_rows = answers_query.scalars().all()
                answer_by_assignment: dict = {a.assignment_id: a for a in answer_rows}

                def _extract_q_meta(snapshot: dict) -> tuple:
                    """Returns (question_text, question_type, options, reference, correct_index, rubric, points_max)."""
                    qcfg = snapshot.get("question_config") if isinstance(snapshot.get("question_config"), dict) else {}
                    question_text = str(snapshot.get("question_text") or snapshot.get("question") or "").strip()
                    question_type = str(snapshot.get("question_type") or qcfg.get("question_type") or "essay").lower()
                    options = qcfg.get("options") if isinstance(qcfg.get("options"), list) else None
                    reference = None
                    correct_index = None
                    ca = snapshot.get("correct_answer")
                    if isinstance(ca, dict):
                        reference = ca.get("option_text") or ca.get("correct_text") or None
                        for _k in ("correct_index", "option_index", "answer"):
                            if ca.get(_k) is not None:
                                correct_index = ca[_k]
                                break
                    elif isinstance(ca, str) and ca:
                        reference = ca
                    if not reference and isinstance(qcfg.get("correct_text"), str):
                        reference = qcfg["correct_text"]
                    if correct_index is None:
                        for _k in ("correct_answer_index", "correct_index"):
                            if isinstance(qcfg.get(_k), int):
                                correct_index = qcfg[_k]
                                break
                    rubric = qcfg.get("rubric") if isinstance(qcfg.get("rubric"), str) else None
                    points_max = int(snapshot.get("points") or snapshot.get("points_max") or qcfg.get("points") or 10)
                    return question_text, question_type, options, reference, correct_index, rubric, points_max

                assessment_questions = []
                total_points = 0
                earned_points = 0
                correct_count = 0

                for assigned in all_assigned:
                    snapshot = assigned.question_snapshot if isinstance(assigned.question_snapshot, dict) else {}
                    q_text, q_type, options, reference, correct_index, rubric, points_max = _extract_q_meta(snapshot)

                    answer = answer_by_assignment.get(assigned.id)
                    if answer:
                        # Extract selected index from answer payload
                        selected = None
                        if isinstance(answer.answer_data, dict):
                            for _k in ("selected_index", "selected_option", "selected_value"):
                                if answer.answer_data.get(_k) is not None:
                                    selected = answer.answer_data[_k]
                                    break

                        # Compute is_correct for MCQ when DB didn't grade it
                        is_correct = answer.is_correct
                        if is_correct is None and q_type == "mcq" and selected is not None and correct_index is not None:
                            is_correct = (int(selected) == int(correct_index))

                        points_earned = float(answer.points_earned or 0)
                        # Auto-award points for MCQ if computed correct and no points recorded
                        if is_correct and points_earned == 0.0 and q_type == "mcq":
                            points_earned = float(points_max)

                        if is_correct:
                            correct_count += 1

                        # Fallback question text from answer payload
                        if not q_text and isinstance(answer.answer_data, dict):
                            q_text = str(answer.answer_data.get("question_text") or answer.answer_data.get("question") or "").strip()

                        assessment_questions.append({
                            "id": str(answer.question_id),
                            "order": int(answer.question_order or assigned.display_order or 0),
                            "question": q_text,
                            "questionType": q_type,
                            "options": options,
                            "referenceAnswer": reference,
                            "correctIndex": correct_index,
                            "answer": answer.answer_data,
                            "selected": selected,
                            "isCorrect": is_correct,
                            "pointsEarned": points_earned,
                            "pointsMax": points_max,
                            "rubric": rubric,
                            "duration": f"{answer.time_spent_seconds}s" if answer.time_spent_seconds else "N/A",
                        })
                        total_points += points_max
                        earned_points += points_earned
                    else:
                        # Unanswered question — include it with no answer
                        assessment_questions.append({
                            "id": str(snapshot.get("question_id") or f"assigned-{assigned.id}"),
                            "order": int(assigned.display_order or 0),
                            "question": q_text,
                            "questionType": q_type,
                            "options": options,
                            "referenceAnswer": reference,
                            "correctIndex": correct_index,
                            "answer": None,
                            "selected": None,
                            "isCorrect": None,
                            "pointsEarned": 0.0,
                            "pointsMax": points_max,
                            "rubric": rubric,
                            "duration": "N/A",
                        })
                        total_points += points_max

                # Sort by display order
                assessment_questions.sort(key=lambda x: x["order"])
                response.assessmentQuestions = assessment_questions
                
                # Populate assessment_data from actual answers and session
                if all_assigned or latest_assessment_session:
                    time_spent = latest_assessment_session.time_spent_seconds or 0
                    duration_str = f"{time_spent // 60}m {time_spent % 60}s" if time_spent > 0 else "N/A"
                    # Prefer session-level total_score (set at grading time), fall back to computed
                    session_score = latest_assessment_session.total_score
                    if session_score is not None:
                        percentage_score = float(session_score)
                    else:
                        percentage_score = (earned_points / total_points * 100) if total_points > 0 else 0

                    assessment_data = {
                        "questionsCorrect": correct_count,
                        "questionsTotal": len(all_assigned),
                        "completedAt": latest_assessment_session.submitted_at.isoformat() if latest_assessment_session.submitted_at else "N/A",
                        "duration": duration_str,
                        "topicScores": [],
                        "totalPoints": earned_points,
                        "maxPoints": total_points,
                        "percentageScore": round(percentage_score, 1)
                    }

            
            # Fetch video interview responses
            from app.models import OngoingInterview, InterviewResponse
            interview_query = await self.session.execute(
                select(OngoingInterview)
                .where(OngoingInterview.application_id == app.id)
                .order_by(OngoingInterview.started_at.desc())
                .limit(1)
            )
            interview_session = interview_query.scalar_one_or_none()
            
            if interview_session:
                # Update interview status based on session status
                if interview_session.status == "completed":
                    pipeline_status["aiInterview"]["status"] = "completed"
                    pipeline_status["aiInterview"]["completedAt"] = interview_session.completed_at.isoformat() if interview_session.completed_at else None
                elif interview_session.status == "in_progress":
                    pipeline_status["aiInterview"]["status"] = "in-progress"
                
                # Fetch interview responses
                responses_query = await self.session.execute(
                    select(InterviewResponse)
                    .where(InterviewResponse.session_id == interview_session.session_id)
                    .order_by(InterviewResponse.question_order)
                )
                responses = responses_query.scalars().all()
                
                video_interview_questions = []
                total_duration = 0
                
                for resp in responses:
                    # Score is stored as 0-100 decimal, divide by 10 to get out of 10 format
                    ai_score = float(resp.ai_score) if resp.ai_score else 0
                    score_out_of_10 = round(ai_score / 10, 1) if ai_score > 0 else None
                    
                    if resp.duration_seconds:
                        total_duration += resp.duration_seconds
                    
                    ai_feedback_raw = resp.ai_feedback
                    feedback_text = None
                    criteria_scores = None
                    if isinstance(ai_feedback_raw, dict):
                        feedback_text = ai_feedback_raw.get("feedback")
                        criteria_scores = ai_feedback_raw.get("criteria_scores")
                    elif isinstance(ai_feedback_raw, str):
                        feedback_text = ai_feedback_raw

                    video_interview_questions.append({
                        "id": str(resp.response_id),
                        "order": resp.question_order,
                        "question": resp.question_text,
                        "videoUrl": sign_media(resp.video_url),
                        "transcript": resp.transcript,
                        "score": score_out_of_10,
                        "feedback": feedback_text,
                        "criteriaScores": criteria_scores,
                        "duration": f"{resp.duration_seconds}s" if resp.duration_seconds else "N/A",
                        "emotionAnalysis": resp.emotion_analysis,
                        "processingStatus": resp.processing_status,
                    })
                
                response.videoInterviewQuestions = video_interview_questions
                
                # Update interview data with actual duration
                if responses:
                    total_duration_str = f"{total_duration}s" if total_duration > 0 else "N/A"
                    interview_data = {
                        "completedAt": interview_session.completed_at.isoformat() if interview_session.completed_at else "N/A",
                        "duration": total_duration_str,
                        "overallFeedback": interview_session.ai_analysis.get("summary", "") if interview_session.ai_analysis and isinstance(interview_session.ai_analysis, dict) else "Interview completed"
                    }
            
            # Set resume URL
            response.resumeUrl = sign_media(app.resume_url)
            
        response.pipelineStatus = pipeline_status
        response.assessmentData = assessment_data
        response.interviewData = interview_data
        # Expose live interview session ID so the front-end results panel can load it
        liv2_status = pipeline_status.get("liveInterview", {})
        if liv2_status.get("sessionId"):
            response.liveInterviewData = {
                "sessionId": liv2_status["sessionId"],
                "status": liv2_status.get("status"),
            }
        response.githubStats = github_stats
        response.githubAnalysis = github_analysis
        response.githubPersonalization = github_personalization
        
        return response

    async def update_profile(self, candidate_id: UUID, data: CandidateUpdate) -> CandidateProfile:
        candidate = await self.get_profile(candidate_id)
        if not candidate:
            return None
        
        update_data = data.model_dump(exclude_unset=True)
        for key, value in update_data.items():
            setattr(candidate, key, value)
            
        await self.session.commit()
        await self.session.refresh(candidate)
        return candidate

    # Application operations
    async def _require_position(self, position_id: UUID) -> None:
        owned = await self.session.execute(
            select(Position.id).where(Position.id == position_id, Position.organization_id == self.organization_id)
        )
        if owned.scalar_one_or_none() is None:
            raise NotFoundException("Position not found")

    async def create_application(self, candidate_id: UUID, data: ApplicationCreate) -> CandidateApplication:
        await self._require_position(data.position_id)
        owned = await self.session.execute(
            select(CandidateProfile.id).where(
                CandidateProfile.id == candidate_id, CandidateProfile.organization_id == self.organization_id
            )
        )
        if owned.scalar_one_or_none() is None:
            raise NotFoundException("Candidate not found")

        # Check if already applied
        query = select(CandidateApplication).where(
            CandidateApplication.candidate_id == candidate_id,
            CandidateApplication.position_id == data.position_id,
            CandidateApplication.is_deleted == False
        )
        result = await self.session.execute(query)
        existing = result.scalar_one_or_none()
        
        if existing:
            return existing

        # Create application
        application = CandidateApplication(
            organization_id=self.organization_id,
            candidate_id=candidate_id,
            position_id=data.position_id,
            status="applied",
            resume_url=data.resume_url,
            cover_letter=data.cover_letter,
            source=data.source or "manual_upload",
            # DB column is TIMESTAMP WITHOUT TIME ZONE — must be tz-naive (matches model default).
            applied_at=datetime.utcnow(),
        )
        self.session.add(application)
        await self.session.commit()
        await self.session.refresh(application)

        # Ensure we have an ingestion-time pre-score snapshot for this application.
        position_res = await self.session.execute(
            select(Position).where(
                Position.id == data.position_id,
                Position.organization_id == self.organization_id,
                Position.is_deleted == False,
            )
        )
        position = position_res.scalar_one_or_none()

        candidate_res = await self.session.execute(
            select(CandidateProfile).where(CandidateProfile.id == candidate_id)
        )
        candidate = candidate_res.scalar_one_or_none()

        github_res = await self.session.execute(
            select(GitHubAnalysis).where(
                GitHubAnalysis.candidate_id == candidate_id,
                GitHubAnalysis.organization_id == self.organization_id,
            )
        )
        github = github_res.scalar_one_or_none()

        if position and candidate:
            cv_res = await self.session.execute(
                select(CVAnalysis).where(CVAnalysis.application_id == application.id)
            )
            cv = cv_res.scalar_one_or_none()

            if not cv:
                cv = CVAnalysis(
                    application_id=application.id,
                    organization_id=self.organization_id,
                    cv_file_url=data.resume_url,
                    parsed_data={},
                    skills=[],
                    experience_years=0,
                    match_score=0,
                )

            parsed_data = cv.parsed_data if isinstance(cv.parsed_data, dict) else {}
            parsed_data.setdefault("contact_info", {})
            parsed_data["contact_info"]["email"] = candidate.email
            parsed_data.setdefault("summary", f"Candidate profile for {candidate.full_name}")

            scorer = PreScoreService(self.organization_id)
            jd_critic_result = position.jd_hdeval_qag if isinstance(position.jd_hdeval_qag, dict) else None
            if not jd_critic_result:
                jd_critic_result = await scorer.run_position_jd_critic(
                    job_title=position.job_title,
                    job_description=position.job_description,
                    required_skills=position.required_skills if isinstance(position.required_skills, list) else [],
                    years_of_experience=position.years_of_experience,
                )
                position.jd_hdeval_qag = jd_critic_result
                self.session.add(position)

            prescore = await scorer.score_candidate_prescore(
                job_title=position.job_title,
                job_description=position.job_description,
                required_skills=position.required_skills,
                years_of_experience=position.years_of_experience,
                candidate_skills=cv.skills or [],
                candidate_experience_years=float(cv.experience_years or 0.0),
                candidate_parsed_data=parsed_data,
                github_analysis_data={
                    "contribution_score": github.contribution_score if github else None,
                    "code_quality_score": github.code_quality_score if github else None,
                    "repo_count": github.repo_count if github else None,
                },
                jd_critic_result=jd_critic_result,
                profile_embedding=cv.profile_embedding,
                jd_embedding=position.jd_embedding,
                position_experience_level=getattr(position, "experience_level", None),
                position_education_level=getattr(position, "education_level", None),
                jd_keywords=position.jd_keywords if isinstance(position.jd_keywords, dict) else None,
            )

            parsed_data["prescore_v2"] = prescore
            cv.parsed_data = parsed_data
            cv.match_score = prescore["pre_score_final"]
            cv.analyzed_at = datetime.utcnow()

            self.session.add(cv)
            await self.session.commit()

            # If criteria were already approved for this position, auto-register a correction task
            # for this newly added candidate so background-task history reflects the trigger.
            artifact = position.jd_hdeval_qag if isinstance(position.jd_hdeval_qag, dict) else {}
            approved_questions = artifact.get("approved_questions") if isinstance(artifact.get("approved_questions"), list) else []
            is_criteria_approved = str(artifact.get("status") or "").lower() == "approved" and len(approved_questions) > 0

            if is_criteria_approved:
                now = datetime.utcnow()
                correction_job = QAGProcessingJob(
                    organization_id=self.organization_id,
                    position_id=position.id,
                    application_id=application.id,
                    candidate_id=candidate_id,
                    created_by_user_id=None,
                    job_type="qag_resume_correction",
                    status="completed",
                    source_provider=str(artifact.get("provider") or "ai-service:ollama"),
                    total_items=1,
                    processed_items=1,
                    summary={
                        "position_id": str(position.id),
                        "application_id": str(application.id),
                        "candidate_id": str(candidate_id),
                        "applications_scored": 1,
                        "candidates_found": 1,
                        "candidates_processed": 1,
                        "candidates_skipped": 0,
                        "zero_reason": None,
                        "trigger": "candidate_application_created",
                    },
                    started_at=now,
                    completed_at=now,
                )
                self.session.add(correction_job)
                await self.session.commit()
        return application

    async def list_applications_by_candidate(self, candidate_id: UUID) -> list[CandidateApplication]:
        query = select(CandidateApplication).where(
            CandidateApplication.candidate_id == candidate_id,
            CandidateApplication.organization_id == self.organization_id,
            CandidateApplication.is_deleted == False
        )
        result = await self.session.execute(query)
        return result.scalars().all()

    async def get_suspect_review(self, candidate_id: UUID, application_id: UUID | None = None) -> dict:
        """Get real suspect-review timeline from proctoring flags."""
        app_filter = ""
        params: dict[str, object] = {
            "candidate_id": candidate_id,
            "org_id": self.organization_id,
        }
        if application_id is not None:
            app_filter = " AND ca.application_id = :application_id "
            params["application_id"] = application_id

        candidate_row = await self.session.execute(
            text(
                f"""
                SELECT
                  cp.candidate_id,
                  cp.full_name,
                  COALESCE(cg.group_name, 'Unknown Group') AS group_name,
                  COALESCE(p.job_title, 'Unknown Position') AS position_title,
                  ca.application_id
                FROM candidate_profiles cp
                JOIN candidate_applications ca
                  ON ca.candidate_id = cp.candidate_id
                LEFT JOIN candidate_groups cg
                  ON cg.group_id = ca.group_id
                LEFT JOIN positions p
                  ON p.position_id = ca.position_id
                WHERE cp.candidate_id = :candidate_id
                  AND ca.organization_id = :org_id
                  AND ca.is_deleted = false
                  {app_filter}
                ORDER BY ca.applied_at DESC
                LIMIT 1
                """
            ),
            params,
        )
        candidate = candidate_row.mappings().first()
        if not candidate:
            return {
                "candidate_id": str(candidate_id),
                "candidate_name": "Unknown Candidate",
                "group_name": "Unknown Group",
                "position_title": "Unknown Position",
                "current_module": "Assessment",
                "recording_url": None,
                "webcam_recording_url": None,
                "screen_recording_compressed_url": None,
                "webcam_recording_compressed_url": None,
                "duration": 0,
                "suspicious_timestamps": [],
                "flags": [],
            }

        app_id = application_id or candidate["application_id"]
        recording_row = await self.session.execute(
            text(
                """
                SELECT
                  oa.recording_url,
                  oa.webcam_recording_url,
                  oa.screen_recording_compressed_url,
                  oa.webcam_recording_compressed_url
                FROM ongoing_assessments oa
                WHERE oa.application_id = :application_id
                  AND oa.status IN ('completed', 'in_progress')
                  AND (oa.recording_url IS NOT NULL OR oa.webcam_recording_url IS NOT NULL)
                ORDER BY COALESCE(oa.submitted_at, oa.started_at) DESC
                LIMIT 1
                """
            ),
            {"application_id": app_id},
        )
        recording = recording_row.mappings().first()

        flags_row = await self.session.execute(
            text(
                """
                SELECT
                  pf.flag_id,
                  pf.timestamp_seconds,
                  pf.event_type,
                  pf.severity,
                  pf.session_type,
                  pf.evidence,
                  pf.status,
                  pf.priority_weight,
                  pf.created_at
                FROM proctoring_flags pf
                WHERE pf.application_id = :application_id
                ORDER BY COALESCE(pf.timestamp_seconds, 0) ASC, pf.created_at ASC
                """
            ),
            {"application_id": app_id},
        )
        rows = flags_row.mappings().all()

        max_ts = 0
        suspicious_timestamp_buckets: set[int] = set()
        mapped_flags: list[dict] = []
        for row in rows:
            ts = int(row["timestamp_seconds"] or 0)
            max_ts = max(max_ts, ts)
            suspicious_timestamp_buckets.add((ts // 5) * 5)

            module = "Assessment" if row["session_type"] == "assessment" else "AI Interview"
            event = str(row["event_type"] or "unknown_event").replace("_", " ").title()

            evidence_obj = row["evidence"]
            if isinstance(evidence_obj, str):
                try:
                    evidence_obj = json.loads(evidence_obj)
                except json.JSONDecodeError:
                    evidence_obj = {"raw": evidence_obj}

            note = ""
            evidence_text = ""
            metadata_payload: dict | None = None
            proof_payload: dict | None = None
            if isinstance(evidence_obj, dict):
                metadata = evidence_obj.get("metadata") if isinstance(evidence_obj.get("metadata"), dict) else {}
                proof = metadata.get("proof") if isinstance(metadata.get("proof"), dict) else {}
                metadata_payload = metadata if metadata else None
                proof_payload = proof if proof else None
                note = str(proof.get("adapter_mode") or evidence_obj.get("evidence") or "").strip()
                if proof:
                    evidence_text = f"model_backed={proof.get('model_backed')} mode={proof.get('adapter_mode')}"
                elif evidence_obj.get("source"):
                    evidence_text = f"source={evidence_obj.get('source')}"

            pw = row["priority_weight"]
            mapped_flags.append(
                {
                    "id": str(row["flag_id"]),
                    "timestamp": ts,
                    "timeDisplay": f"{ts // 60}:{str(ts % 60).zfill(2)}",
                    "event": event,
                    "severity": str(row["severity"] or "low").lower(),
                    "module": module,
                    "evidence": evidence_text or "No structured evidence",
                    "metadata": metadata_payload,
                    "proof": proof_payload,
                    "notes": note,
                    "status": str(row["status"] or "pending").lower(),
                    "priority_weight": float(pw) if pw is not None else None,
                }
            )

        current_module = "Assessment"
        if rows:
            latest_session_type = rows[-1]["session_type"]
            current_module = "Assessment" if latest_session_type == "assessment" else "AI Interview"

        return {
            "candidate_id": str(candidate["candidate_id"]),
            "application_id": str(app_id),
            "candidate_name": candidate["full_name"],
            "group_name": candidate["group_name"],
            "position_title": candidate["position_title"],
            "current_module": current_module,
            "recording_url": sign_media(recording["recording_url"]) if recording else None,
            "webcam_recording_url": sign_media(recording["webcam_recording_url"]) if recording else None,
            "screen_recording_compressed_url": sign_media(recording["screen_recording_compressed_url"]) if recording else None,
            "webcam_recording_compressed_url": sign_media(recording["webcam_recording_compressed_url"]) if recording else None,
            "duration": max(60, max_ts + 30 if max_ts > 0 else 0),
            "suspicious_timestamps": sorted(suspicious_timestamp_buckets),
            "flags": mapped_flags,
        }

    async def persist_suspect_review_artifacts(
        self,
        candidate_id: UUID,
        reviewer_user_id: UUID,
        suspicious_timestamps: list[int],
        application_id: UUID | None = None,
        window_seconds: int = 5,
    ) -> dict:
        if not suspicious_timestamps:
            return {
                "saved_segments": 0,
                "updated_flags": 0,
                "application_id": str(application_id) if application_id else None,
                "artifacts": [],
            }

        app_filter = ""
        params: dict[str, object] = {
            "candidate_id": candidate_id,
            "org_id": self.organization_id,
        }
        if application_id is not None:
            app_filter = " AND ca.application_id = :application_id "
            params["application_id"] = application_id

        app_row = await self.session.execute(
            text(
                f"""
                SELECT ca.application_id
                FROM candidate_applications ca
                WHERE ca.candidate_id = :candidate_id
                  AND ca.organization_id = :org_id
                  AND ca.is_deleted = false
                  {app_filter}
                ORDER BY ca.applied_at DESC
                LIMIT 1
                """
            ),
            params,
        )
        resolved_app = app_row.mappings().first()
        if not resolved_app:
            return {
                "saved_segments": 0,
                "updated_flags": 0,
                "application_id": str(application_id) if application_id else None,
                "artifacts": [],
            }

        resolved_application_id = resolved_app["application_id"]
        flag_rows = await self.session.execute(
            text(
                """
                SELECT pf.flag_id, pf.timestamp_seconds, pf.evidence
                FROM proctoring_flags pf
                WHERE pf.application_id = :application_id
                ORDER BY COALESCE(pf.timestamp_seconds, 0) ASC, pf.created_at ASC
                """
            ),
            {"application_id": resolved_application_id},
        )
        flags = flag_rows.mappings().all()
        if not flags:
            return {
                "saved_segments": 0,
                "updated_flags": 0,
                "application_id": str(resolved_application_id),
                "artifacts": [],
            }

        safe_window = max(1, int(window_seconds or 5))
        normalized_timestamps = sorted({max(0, int(ts)) for ts in suspicious_timestamps})

        artifacts: list[dict] = []
        updates_by_flag: dict[UUID, dict] = {}

        for ts in normalized_timestamps:
            chosen_flag = min(
                flags,
                key=lambda row: abs(int(row["timestamp_seconds"] or 0) - ts),
            )
            artifact = {
                "artifact_id": str(uuid4()),
                "artifact_type": "decompressed_segment",
                "segment_start_second": ts,
                "segment_end_second": ts + safe_window,
                "timestamp_bucket_seconds": safe_window,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "created_by_user_id": str(reviewer_user_id),
                "linked_flag_id": str(chosen_flag["flag_id"]),
            }
            artifacts.append(artifact)

            flag_id = chosen_flag["flag_id"]
            existing_evidence = updates_by_flag.get(flag_id)
            if existing_evidence is None:
                raw = chosen_flag["evidence"]
                if isinstance(raw, str):
                    try:
                        existing_evidence = json.loads(raw)
                    except json.JSONDecodeError:
                        existing_evidence = {"raw": raw}
                elif isinstance(raw, dict):
                    existing_evidence = raw
                else:
                    existing_evidence = {}
            if not isinstance(existing_evidence, dict):
                existing_evidence = {}

            metadata = existing_evidence.get("metadata")
            if not isinstance(metadata, dict):
                metadata = {}

            review_artifacts = metadata.get("review_artifacts")
            if not isinstance(review_artifacts, list):
                review_artifacts = []

            review_artifacts.append(artifact)
            metadata["review_artifacts"] = review_artifacts
            metadata["suspect_timestamps"] = normalized_timestamps
            existing_evidence["metadata"] = metadata
            updates_by_flag[flag_id] = existing_evidence

        for flag_id, payload in updates_by_flag.items():
            await self.session.execute(
                text(
                    """
                    UPDATE proctoring_flags
                    SET evidence = :evidence,
                        reviewed_by_user_id = :reviewed_by,
                        status = CASE WHEN status = 'pending' THEN 'reviewed' ELSE status END
                    WHERE flag_id = :flag_id
                    """
                ),
                {
                    "flag_id": flag_id,
                    "evidence": json.dumps(payload),
                    "reviewed_by": reviewer_user_id,
                },
            )

        await self.session.commit()

        return {
            "saved_segments": len(artifacts),
            "updated_flags": len(updates_by_flag),
            "application_id": str(resolved_application_id),
            "artifacts": artifacts,
        }

    # Bulk Upload
    async def process_zip_upload(self, file_content: bytes, position_id: UUID) -> CandidateUploadResponse:
        await self._require_position(position_id)
        success_count = 0
        failed_count = 0
        errors = []
        created_candidates = []

        try:
            with zipfile.ZipFile(io.BytesIO(file_content)) as z:
                for filename in z.namelist():
                    # Skip directories and hidden files
                    if filename.endswith('/') or filename.startswith('__MACOSX') or filename.startswith('.'):
                        continue
                        
                    try:
                        # Simple extraction of name from filename (remove extension)
                        name_part = os.path.basename(filename)
                        full_name = os.path.splitext(name_part)[0].replace('_', ' ').replace('-', ' ').title()
                        
                        # Generate a placeholder email since we can't extract it easily yet
                        # In a real system, we'd use a resume parser here.
                        # We'll use a deterministic email based on name+position to avoid duplicates if re-uploaded
                        safe_name = "".join(c for c in full_name if c.isalnum()).lower()
                        email = f"{safe_name}_{str(position_id)[:8]}@imported.candidate"
                        
                        # Create Profile
                        profile_data = CandidateCreate(
                            full_name=full_name,
                            email=email,
                            linkedin_url=None,
                            github_url=None,
                            portfolio_url=None
                        )
                        
                        candidate = await self.create_profile(profile_data)

                        app_data = ApplicationCreate(
                            position_id=position_id,
                            resume_url=None,
                            source="zip_import"
                        )
                        await self.create_application(candidate.id, app_data)

                        created_candidates.append(CandidateResponse.model_validate(candidate))
                        success_count += 1
                        
                    except Exception as e:
                        failed_count += 1
                        errors.append(f"Failed to process {filename}: {str(e)}")
                        print(f"Error processing {filename}: {e}")

        except zipfile.BadZipFile:
            return CandidateUploadResponse(
                total_processed=0,
                success_count=0,
                failed_count=0,
                errors=["Invalid zip file"],
                created_candidates=[]
            )
        except Exception as e:
            return CandidateUploadResponse(
                total_processed=0,
                success_count=0,
                failed_count=0,
                errors=[f"Unexpected error: {str(e)}"],
                created_candidates=[]
            )

        return CandidateUploadResponse(
            total_processed=success_count + failed_count,
            success_count=success_count,
            failed_count=failed_count,
            errors=errors,
            created_candidates=created_candidates
        )

    async def process_multiple_files_upload(self, files: list[tuple[str, bytes]], position_id: UUID) -> CandidateUploadResponse:
        await self._require_position(position_id)
        success_count = 0
        failed_count = 0
        errors = []
        created_candidates = []

        for filename, file_content in files:
            # Skip directories and hidden files (just in case they are uploaded)
            if filename.endswith('/') or filename.startswith('__MACOSX') or filename.startswith('.'):
                continue
                
            try:
                # Simple extraction of name from filename (remove extension)
                name_part = os.path.basename(filename)
                full_name = os.path.splitext(name_part)[0].replace('_', ' ').replace('-', ' ').title()
                
                # Generate a placeholder email since we can't extract it easily yet
                # In a real system, we'd use a resume parser here.
                # We'll use a deterministic email based on name+position to avoid duplicates if re-uploaded
                safe_name = "".join(c for c in full_name if c.isalnum()).lower()
                email = f"{safe_name}_{str(position_id)[:8]}@imported.candidate"
                
                # Create Profile
                profile_data = CandidateCreate(
                    full_name=full_name,
                    email=email,
                    linkedin_url=None,
                    github_url=None,
                    portfolio_url=None
                )
                
                candidate = await self.create_profile(profile_data)

                app_data = ApplicationCreate(
                    position_id=position_id,
                    resume_url=None,
                    source="bulk_import"
                )
                await self.create_application(candidate.id, app_data)

                created_candidates.append(CandidateResponse.model_validate(candidate))
                success_count += 1
                
            except Exception as e:
                failed_count += 1
                errors.append(f"Failed to process {filename}: {str(e)}")
                print(f"Error processing {filename}: {e}")

        return CandidateUploadResponse(
            total_processed=success_count + failed_count,
            success_count=success_count,
            failed_count=failed_count,
            errors=errors,
            created_candidates=created_candidates
        )
