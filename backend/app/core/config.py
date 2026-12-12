"""Service settings read from CLAIMS_* environment variables or backend/.env.

Secrets (API keys, the MongoDB URI) are SecretStr values and are never printed or logged.
"""

import json
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

LOCAL_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:5174", "http://127.0.0.1:5174"]


class Settings(BaseSettings):
    """Every setting, read from CLAIMS_* environment variables or backend/.env."""

    model_config = SettingsConfigDict(
        env_prefix="CLAIMS_",
        env_file=Path(__file__).resolve().parents[2] / ".env",
        env_file_encoding="utf-8",
        extra="ignore",  # tolerate retired keys left in an old .env
    )

    mongodb_uri: SecretStr = SecretStr("mongodb://127.0.0.1:27017")
    mongodb_database: str = "claims_ai"
    app_name: str = Field(default="Claims AI", min_length=1)
    provider_api_key: SecretStr | None = Field(default=None, repr=False, exclude=True)
    chat_provider: Literal["ollama", "gemini"] = "gemini"
    ollama_model: str = Field(default="gemma4:e2b", min_length=1)
    ollama_url: str = "http://127.0.0.1:11434"
    # "full": the Policy Agent searches with tools. "light": one model call, for tight rate limits.
    agent_mode: Literal["full", "light"] = "full"
    generation_model: str = Field(default="gemini-3.5-flash-lite", min_length=1)
    embedding_model: str = Field(default="gemini-embedding-2", min_length=1)
    embedding_dimensions: int = Field(default=768, gt=0)
    qdrant_url: str | None = None
    qdrant_api_key: SecretStr | None = Field(default=None, repr=False, exclude=True)
    qdrant_path: str | None = None
    qdrant_collection: str = Field(default="claims_m03_v1", min_length=1)
    # Comma-separated in the environment, e.g. "https://my-app.vercel.app,http://localhost:5173".
    cors_origins: Annotated[list[str], NoDecode] = Field(default_factory=lambda: list(LOCAL_ORIGINS))
    request_timeout_seconds: float = Field(default=180.0, gt=0)
    # Build the search index at startup when it is missing (a fresh container has an empty disk).
    auto_index: bool = True
    # Public-demo abuse limit: claim submissions per client IP per window. 0 turns it off.
    rate_limit_requests: int = Field(default=10, ge=0)
    rate_limit_window_seconds: int = Field(default=60, gt=0)
    # Per user (the web app's anonymous id), on top of the per-IP limit above. 0 turns a limit off.
    rate_limit_client_requests: int = Field(default=5, ge=0)
    rate_limit_client_window_seconds: int = Field(default=600, gt=0)
    rate_limit_client_daily: int = Field(default=20, ge=0)
    # Behind a proxy such as Render, the client IP is the first X-Forwarded-For entry.
    trust_forwarded_for: bool = False

    @field_validator("cors_origins", mode="before")
    @classmethod
    def split_origins(cls, value):
        """Allow the CORS origins to be written as a comma-separated list."""
        if isinstance(value, str):
            text = value.strip()
            if text.startswith("["):  # the older JSON-list form still works
                return json.loads(text)
            return [origin.strip().rstrip("/") for origin in text.split(",") if origin.strip()]
        return value
