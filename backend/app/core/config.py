"""
Application settings loaded from environment variables
"""

from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    PROJECT_NAME: str = "EraMatch"
    API_V1_STR: str = "/api/v1"
    DEBUG: bool = False  # turns on developer routes, development only
    BACKEND_CORS_ORIGINS: list[str] = [
        "http://localhost:5173",
        "http://localhost:5174",
        "http://localhost:3000",
        "http://localhost:3001",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:5174",
    ]

    # Database
    DATABASE_URL: str = ""
    SUPABASE_URL: str = ""
    SUPABASE_KEY: str = ""
    SUPABASE_SERVICE_KEY: str = ""

    # Security
    SECRET_KEY: str = ""  # required, 32+ characters
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    ALGORITHM: str = "HS256"

    # Celery
    CELERY_BROKER_URL: str = "redis://localhost:6379/0"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/0"

    # Email (SMTP)
    SMTP_TLS: bool = True
    SMTP_PORT: int | None = 587
    SMTP_HOST: str | None = None
    SMTP_USER: str | None = None
    SMTP_PASSWORD: str | None = None
    EMAILS_FROM_EMAIL: str | None = "admin@eramatch.com"
    EMAILS_FROM_NAME: str = "EraMatch"

    # AI/LLM Providers
    # Ollama Cloud - https://ollama.com/blog/cloud-models
    OLLAMA_BASE_URL: str = "https://api.ollama.com"
    OLLAMA_API_KEY: str = ""

    # Google Gemini
    GOOGLE_API_KEY: str = ""

    # Groq
    GROQ_API_KEY: str = ""

    # Default LLM provider: "ollama", "gemini", "groq", "openai"
    DEFAULT_LLM_PROVIDER: str = "ollama"
    DEFAULT_LLM_MODEL: str = "gemini-3-flash-preview:cloud"
    DEFAULT_EMBEDDING_PROVIDER: str = "gemini"

    # PreScore HD Eval + QAG runtime controls
    PRESCORE_USE_AI_SERVICE: bool = True
    PRESCORE_LLM_PROVIDER: str = "ollama"
    PRESCORE_LLM_MODEL: str | None = None
    PRESCORE_AI_SERVICE_TIMEOUT_SECONDS: float = 600.0
    PRESCORE_ALLOW_FALLBACK: bool = False

    # Internal Services
    AI_SERVICE_URL: str = "http://127.0.0.1:8001"
    AI_SERVICE_KEY: str = ""  # Required, same value as in ai-service/.env
    BACKEND_URL: str = "http://127.0.0.1:8000"
    WEBHOOK_SECRET: str = ""  # required, same value as in ai-service/.env
    GITHUB_TOKEN: str = ""

    # candidate code only runs in this sandbox; empty means code is not run
    CODE_RUNNER_BACKEND: str = ""  # "modal"
    MODAL_TOKEN_ID: str = ""
    MODAL_TOKEN_SECRET: str = ""

    # Google Drive Integration
    GOOGLE_SERVICE_ACCOUNT_FILE: str = "credentials.json"

    # =========================================================================
    # LIVE INTERVIEW V2 — LiveKit
    # =========================================================================
    LIVEKIT_URL: str = ""  # wss://your-project.livekit.cloud
    LIVEKIT_API_KEY: str = ""
    LIVEKIT_API_SECRET: str = ""

    # =========================================================================
    # LIVE INTERVIEW V2 — Role-based LLM Providers
    # Each role can use a different provider/model with fallback chain
    # =========================================================================
    # Interviewer (live conversation — needs fast model)
    INTERVIEWER_PRIMARY_PROVIDER: str = "ollama"
    INTERVIEWER_PRIMARY_MODEL: str = "gemini-3-flash-preview:cloud"
    INTERVIEWER_SECONDARY_PROVIDER: str = ""
    INTERVIEWER_SECONDARY_MODEL: str = ""
    INTERVIEWER_TERTIARY_PROVIDER: str = ""
    INTERVIEWER_TERTIARY_MODEL: str = ""

    # Judge (async scoring — needs strong reasoning)
    JUDGE_PRIMARY_PROVIDER: str = "ollama"
    JUDGE_PRIMARY_MODEL: str = "gemma3:12b-cloud"
    JUDGE_SECONDARY_PROVIDER: str = ""
    JUDGE_SECONDARY_MODEL: str = ""
    # Fallback model when primary judge model (e.g. gemini-2.5-flash-lite) is quota-exhausted
    FALLBACK_JUDGE_MODEL: str = "gemma3:4b-cloud"

    # Helper (classification, tags — needs fast model)
    HELPER_PRIMARY_PROVIDER: str = "ollama"
    HELPER_PRIMARY_MODEL: str = "gemini-3-flash-preview:cloud"
    HELPER_SECONDARY_PROVIDER: str = ""
    HELPER_SECONDARY_MODEL: str = ""

    # Rubric builder (one-time generation — needs strong model)
    RUBRIC_BUILDER_PRIMARY_PROVIDER: str = "ollama"
    RUBRIC_BUILDER_PRIMARY_MODEL: str = "gemma3:12b-cloud"
    RUBRIC_BUILDER_SECONDARY_PROVIDER: str = ""
    RUBRIC_BUILDER_SECONDARY_MODEL: str = ""

    # Portal Tunnels
    RECRUITER_URL: str = "http://localhost:5173"
    CANDIDATE_URL: str = "http://localhost:5174"

    # =========================================================================
    # LIVE INTERVIEW V2 — TTS Providers
    # =========================================================================
    TTS_PRIMARY_PROVIDER: str = "google_tts"
    TTS_PRIMARY_VOICE: str = "en-US-Wavenet-D"
    TTS_SECONDARY_PROVIDER: str = "elevenlabs"
    TTS_SECONDARY_VOICE: str = "Rachel"
    TTS_TERTIARY_PROVIDER: str = "edge_tts"

    # =========================================================================
    # LIVE INTERVIEW V2 — STT Providers
    # =========================================================================
    STT_PRIMARY_PROVIDER: str = "google_stt"
    STT_PRIMARY_MODEL: str = "chirp_2"
    STT_SECONDARY_PROVIDER: str = "faster_whisper_local"
    STT_SECONDARY_MODEL: str = "distil-large-v3"

    # =========================================================================
    # LIVE INTERVIEW V2 — External API Keys
    # =========================================================================
    GOOGLE_APPLICATION_CREDENTIALS: str = ""  # Path to service account JSON for STT/TTS
    ELEVEN_API_KEY: str = ""  # ElevenLabs TTS
    OPENAI_API_KEY: str = ""  # OpenAI (if used as provider)


# values that have been published in this repository
_PLACEHOLDERS = {"change-me-in-production", "shared-secret-change-me"}
_REQUIRED_SECRETS = {"SECRET_KEY": 32, "WEBHOOK_SECRET": 16}


def check_required_settings(values: Settings) -> None:
    """Refuse to start with a missing, short or published secret."""
    problems = [] if values.DATABASE_URL else ["DATABASE_URL is not set"]
    for name, length in _REQUIRED_SECRETS.items():
        value = getattr(values, name)
        if len(value) < length or value in _PLACEHOLDERS:
            problems.append(f"{name} must be set to a random value of {length}+ characters")
    if problems:
        raise RuntimeError("Invalid settings: " + "; ".join(problems))


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()


settings = get_settings()
