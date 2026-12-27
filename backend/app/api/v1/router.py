"""
V1 API router - aggregates all routes.
"""
from fastapi import APIRouter

from app.api.v1.consent import router as consent_router
from app.api.v1.analytics import router as analytics_router
from app.api.v1.auth import router as auth_router
from app.api.v1.candidates import router as candidates_router
from app.api.v1.recruiters import router as recruiters_router
from app.api.v1.admin import router as admin_router
from app.api.v1.admin_requests import router as admin_requests_router
from app.api.v1.delegation import router as delegation_router
from app.api.v1.archive import router as archive_router
from app.api.v1.candidate_portal import router as candidate_portal_router
from app.api.v1.candidate_interview import router as candidate_interview_router
from app.api.v1.candidate_assessment import router as candidate_assessment_router
from app.api.v1.debug import router as debug_router
from app.api.v1.groups import router as groups_router
from app.api.v1.grading_checks import router as grading_checks_router
from app.api.v1.results import router as results_router
from app.api.v1.assessments import router as assessments_router
from app.api.v1.questions import router as questions_router
from app.api.v1.background_tasks import router as background_tasks_router
from app.api.v1.cv_ingestion import router as cv_ingestion_router
from app.api.v1.webhooks import router as webhooks_router
from app.routers.monitoring import router as monitoring_router
from app.api.v1.live_interview_v2 import router as live_interview_v2_router
from app.api.v1.technical_settings import internal_router, router as technical_settings_router
from app.api.v1.mcp import router as mcp_router

router = APIRouter()

router.include_router(auth_router)
router.include_router(consent_router)
router.include_router(analytics_router)
router.include_router(candidates_router)
router.include_router(recruiters_router)
router.include_router(admin_router)
router.include_router(admin_requests_router)
router.include_router(delegation_router)
router.include_router(archive_router, prefix="/archive", tags=["Archive"])
router.include_router(candidate_portal_router)
router.include_router(candidate_interview_router)
router.include_router(candidate_assessment_router)
router.include_router(debug_router)
router.include_router(monitoring_router)
router.include_router(groups_router)
router.include_router(grading_checks_router)
router.include_router(results_router)
router.include_router(assessments_router)
router.include_router(questions_router, prefix="/questions", tags=["Questions"])
router.include_router(cv_ingestion_router, prefix="/ingestion", tags=["CV Ingestion"])
router.include_router(webhooks_router, prefix="/webhooks", tags=["Webhooks"])
router.include_router(background_tasks_router)
router.include_router(live_interview_v2_router, prefix="/live-interview-v2", tags=["Live Interview V2"])
router.include_router(technical_settings_router)
router.include_router(internal_router)
router.include_router(mcp_router)
