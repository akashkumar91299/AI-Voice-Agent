from __future__ import annotations

import os
from functools import lru_cache
from typing import Optional

import httpx
from langchain_google_genai import ChatGoogleGenerativeAI

from app.config import get_settings


@lru_cache(maxsize=1)
def _probe_gemini_key_valid(api_key: str) -> bool:
    if not api_key or api_key.startswith("your_"):
        return False
    try:
        resp = httpx.get(
            "https://generativelanguage.googleapis.com/v1beta/models",
            headers={"x-goog-api-key": api_key},
            timeout=4.0,
        )
        return resp.status_code == 200
    except Exception:
        return False


@lru_cache(maxsize=1)
def _probe_langsmith_key_valid(api_key: str, endpoint: str) -> bool:
    if not api_key or api_key.startswith("your_"):
        return False
    try:
        resp = httpx.get(
            f"{endpoint.rstrip('/')}/api/v1/sessions?limit=1",
            headers={"x-api-key": api_key},
            timeout=4.0,
        )
        return resp.status_code == 200
    except Exception:
        return False


def has_live_gemini_key() -> bool:
    settings = get_settings()
    key = (os.environ.get("GOOGLE_API_KEY") or settings.google_api_key or "").strip()
    return _probe_gemini_key_valid(key)


def has_live_langsmith_key() -> bool:
    settings = get_settings()
    key = (os.environ.get("LANGSMITH_API_KEY") or settings.langsmith_api_key or "").strip()
    endpoint = (os.environ.get("LANGSMITH_ENDPOINT") or settings.langsmith_endpoint).strip()
    return _probe_langsmith_key_valid(key, endpoint)


def configure_langsmith_env() -> None:
    """Enable LangSmith tracing only when a valid LANGSMITH_API_KEY is present."""
    settings = get_settings()
    ls_key = (os.environ.get("LANGSMITH_API_KEY") or settings.langsmith_api_key or "").strip()
    endpoint = (os.environ.get("LANGSMITH_ENDPOINT") or settings.langsmith_endpoint).strip()

    if _probe_langsmith_key_valid(ls_key, endpoint):
        os.environ["LANGSMITH_API_KEY"] = ls_key
        os.environ["LANGCHAIN_API_KEY"] = ls_key
        os.environ["LANGSMITH_TRACING"] = settings.langsmith_tracing or "true"
        os.environ["LANGCHAIN_TRACING_V2"] = settings.langsmith_tracing or "true"
        os.environ["LANGSMITH_ENDPOINT"] = endpoint
        os.environ["LANGSMITH_PROJECT"] = settings.langsmith_project
        os.environ["LANGCHAIN_PROJECT"] = settings.langsmith_project
    else:
        os.environ["LANGSMITH_TRACING"] = "false"
        os.environ["LANGCHAIN_TRACING_V2"] = "false"

    g_key = (os.environ.get("GOOGLE_API_KEY") or settings.google_api_key or "").strip()
    if g_key and not g_key.startswith("your_"):
        os.environ["GOOGLE_API_KEY"] = g_key


@lru_cache(maxsize=2)
def get_chat_model(temperature: float = 0.0) -> Optional[ChatGoogleGenerativeAI]:
    configure_langsmith_env()
    settings = get_settings()
    api_key = (os.environ.get("GOOGLE_API_KEY") or settings.google_api_key or "").strip()
    if not _probe_gemini_key_valid(api_key):
        return None
    return ChatGoogleGenerativeAI(
        model=settings.gemini_model,
        google_api_key=api_key,
        temperature=temperature,
        max_retries=2,
    )
