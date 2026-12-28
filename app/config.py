from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # LLM
    google_api_key: str = os.getenv("GOOGLE_API_KEY", "")
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

    # LangSmith
    langsmith_tracing: str = os.getenv("LANGSMITH_TRACING", "true")
    langsmith_endpoint: str = os.getenv("LANGSMITH_ENDPOINT", "https://api.smith.langchain.com")
    langsmith_api_key: str = os.getenv("LANGSMITH_API_KEY", "")
    langsmith_project: str = os.getenv("LANGSMITH_PROJECT", "shramii-voice-ai-agent")

    # PostgreSQL
    postgres_host: str = os.getenv("POSTGRES_HOST", "localhost")
    postgres_port: int = int(os.getenv("POSTGRES_PORT", "5432"))
    postgres_user: str = os.getenv("POSTGRES_USER", "voiceagent")
    postgres_password: str = os.getenv("POSTGRES_PASSWORD", "voiceagent_pass")
    postgres_db: str = os.getenv("POSTGRES_DB", "appliance_repair")
    database_url: str = os.getenv(
        "DATABASE_URL",
        "postgresql+psycopg://voiceagent:voiceagent_pass@localhost:5432/appliance_repair",
    )

    # MongoDB
    mongo_uri: str = os.getenv(
        "MONGO_URI",
        "mongodb://voiceagent:voiceagent_pass@localhost:27017/?authSource=admin",
    )
    mongo_db: str = os.getenv("MONGO_DB", "appliance_repair_logs")

    # App
    app_host: str = os.getenv("APP_HOST", "0.0.0.0")
    app_port: int = int(os.getenv("APP_PORT", "8000"))
    use_mock_llm_fallback: bool = os.getenv("USE_MOCK_LLM_FALLBACK", "false").lower() == "true"

    # Twilio Voice (Trial)
    twilio_account_sid: str = os.getenv("TWILIO_ACCOUNT_SID", "")
    twilio_auth_token: str = os.getenv("TWILIO_AUTH_TOKEN", "")
    twilio_from_number: str = os.getenv("TWILIO_FROM_NUMBER", "")
    public_webhook_base_url: str = os.getenv("PUBLIC_WEBHOOK_BASE_URL", "")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
