"""Service settings read from CLAIMS_* environment variables or backend/.env.

Secrets (API keys, the MongoDB URI) are SecretStr values and are never printed or logged.
"""
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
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
    generation_model: str = Field(default="gemini-3.5-flash-lite", min_length=1)
    embedding_model: str = Field(default="gemini-embedding-2", min_length=1)
    embedding_dimensions: int = Field(default=768, gt=0)
    qdrant_url: str | None = None
    qdrant_api_key: SecretStr | None = Field(default=None, repr=False, exclude=True)
    qdrant_path: str | None = None
    qdrant_collection: str = Field(default="claims_m03_v1", min_length=1)
    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:5174",
            "http://127.0.0.1:5174",
        ]
    )
    request_timeout_seconds: float = Field(default=180.0, gt=0)
