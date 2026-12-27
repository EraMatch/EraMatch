from fastapi import APIRouter, Request, HTTPException, Depends, Header
from pydantic import BaseModel
import hmac
import logging

from app.api.deps import get_db
from sqlmodel.ext.asyncio.session import AsyncSession
from app.services.cv_ingestion import CVIngestionService
from app.core.config import settings

router = APIRouter()
logger = logging.getLogger(__name__)

class WebhookCVParsePayload(BaseModel):
    tenant_id: str
    job_id: str
    file_path: str
    status: str
    parsed_data: dict | None = None
    error: str | None = None
    source: str = "upload"

async def verify_webhook_secret(x_webhook_secret: str = Header(None)):
    secret = settings.WEBHOOK_SECRET
    if not secret or not hmac.compare_digest((x_webhook_secret or "").encode(), secret.encode()):
        logger.warning("Webhook refused: missing or wrong secret")
        raise HTTPException(status_code=401, detail="Invalid webhook secret")
    return True

@router.post("/cv-parsed", dependencies=[Depends(verify_webhook_secret)])
async def handle_cv_parsed_webhook(
    payload: WebhookCVParsePayload,
    db: AsyncSession = Depends(get_db)
):
    """
    Called by AI-service when CV parsing finishes (success or failure).
    """
    logger.info(f"Received CV parse webhook for file: {payload.file_path}, status: {payload.status}")
    
    ingestion_service = CVIngestionService(db)
    
    try:
        await ingestion_service.handle_async_parse_result(
            tenant_id=payload.tenant_id,
            job_id=payload.job_id,
            file_path=payload.file_path,
            status=payload.status,
            parsed_data=payload.parsed_data,
            error=payload.error,
            source=payload.source,
        )
        return {"message": "Webhook processed successfully"}
    except Exception as exc:
        logger.error(f"Error processing webhook: {exc}")
        raise HTTPException(status_code=500, detail=str(exc))
