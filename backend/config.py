"""Application configuration and per-request runtime key resolution."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Optional

from pydantic import BaseModel
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
FRONTEND_DIST_DIR = ROOT_DIR / "frontend" / "dist"


class Settings(BaseSettings):
    """Environment-backed application configuration."""

    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    gemini_api_key: str = ""
    gemini_model: str = "gemini-4-hydrogen"
    gemini_embed_model: str = "gemini-embedding-001"

    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"

    serper_api_key: str = ""
    tavily_api_key: str = ""
    hunter_api_key: str = ""
    jina_api_key: str = ""
    courtlistener_api_token: str = ""

    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = "http://localhost:8000/api/gmail/oauth/callback"

    frontend_origin: str = "http://localhost:5173"
    port: int = 8000


class RuntimeKeys(BaseModel):
    """Optional ephemeral API keys supplied in a browser session."""

    gemini_api_key: Optional[str] = None
    openai_api_key: Optional[str] = None
    serper_api_key: Optional[str] = None
    hunter_api_key: Optional[str] = None
    jina_api_key: Optional[str] = None
    courtlistener_api_token: Optional[str] = None


def resolve_key(runtime_value: Optional[str], env_value: str) -> str:
    """Return non-empty runtime override or fall back to environment config."""
    if runtime_value and runtime_value.strip():
        return runtime_value.strip()
    return env_value.strip()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Load cached application settings."""
    return Settings()
