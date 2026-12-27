"""
AI Inference Service - Main FastAPI Application

Generic AI service supporting multiple providers:
- Ollama Cloud for LLM (https://ollama.com)
- Whisper for transcription (faster-whisper)
- HuggingFace models (custom)
"""
import os
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"

import logging

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from config import settings
from routers import llm, custom, transcribe, evaluate, question_import, anomaly_detection, github_analysis, proctoring, cv_parsing, behavioral, model_test
from service_auth import ensure_configured, require_proctoring_client, require_service
from services.llm_client import organization_var

logging.basicConfig(
    level=logging.DEBUG if settings.DEBUG else logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
)

app = FastAPI(
    title="EraMatch AI Service",
    description="AI inference service for LLM, transcription, and custom model operations",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.middleware("http")
async def organization_context(request, call_next):
    """per organization llm settings and limits follow this header."""
    token = organization_var.set(request.headers.get("X-Organization-Id"))
    try:
        return await call_next(request)
    finally:
        organization_var.reset(token)


# Every router needs credentials. Only proctoring is open to candidate tokens.
SERVICE_ONLY = [Depends(require_service)]
PROCTORING_CLIENT = [Depends(require_proctoring_client)]

app.include_router(llm.router, prefix="/llm", tags=["LLM"], dependencies=SERVICE_ONLY)
app.include_router(model_test.router, prefix="/model-test", tags=["Model Test"], dependencies=SERVICE_ONLY)
app.include_router(transcribe.router, prefix="/transcribe", tags=["Transcription"], dependencies=SERVICE_ONLY)
app.include_router(custom.router, prefix="/custom", tags=["Custom Models"], dependencies=SERVICE_ONLY)
app.include_router(evaluate.router, prefix="/evaluate", tags=["Evaluation"], dependencies=SERVICE_ONLY)
app.include_router(question_import.router, prefix="/question-import", tags=["Question Import"], dependencies=SERVICE_ONLY)
app.include_router(anomaly_detection.router, prefix="/anomaly", tags=["Anomaly Detection & HITL"], dependencies=SERVICE_ONLY)
app.include_router(github_analysis.router, prefix="/github-analysis", tags=["GitHub Analysis"], dependencies=SERVICE_ONLY)
app.include_router(proctoring.router, prefix="/proctoring", tags=["Proctoring"], dependencies=PROCTORING_CLIENT)
app.include_router(cv_parsing.router, prefix="/cv-parsing", tags=["CV Parsing"], dependencies=SERVICE_ONLY)
app.include_router(behavioral.router, prefix="/behavioral", tags=["Behavioral"], dependencies=SERVICE_ONLY)


@app.on_event("startup")
async def startup_event():
    """Check credentials, then pre-load Whisper so the first request doesn't crash."""
    ensure_configured()
    from config import settings
    if not settings.USE_MOCK:
        try:
            from services.whisper import get_model
            import threading
            # Load model in a background thread to avoid blocking startup
            def load_model():
                try:
                    model = get_model()
                    if model != "mock":
                        print("[Startup] Whisper model pre-loaded successfully")
                    else:
                        print("[Startup] Whisper model failed, using mock")
                except Exception as e:
                    print(f"[Startup] Whisper pre-load error: {e}")
            t = threading.Thread(target=load_model, daemon=True)
            t.start()
            t.join(timeout=120)  # Wait up to 2 minutes for model download
        except Exception as e:
            print(f"[Startup] Failed to pre-load Whisper: {e}")



@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy", "service": "ai-inference"}
