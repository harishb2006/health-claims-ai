from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="CLAIMS_",
        env_file=Path(__file__).resolve().parents[2] / ".env",
        env_file_encoding="utf-8",
    )

    app_name: str = Field(default="Claims AI", min_length=1)
    provider_api_key: SecretStr | None = Field(default=None, repr=False, exclude=True)
    chat_provider: Literal["ollama", "gemini"] = "ollama"
    ollama_model: str = Field(default="gemma4:e2b", min_length=1)
    ollama_url: str = "http://127.0.0.1:11434"
    generation_model: str = Field(default="gemini-3.8-flash", min_length=1)
    embedding_model: str = Field(default="gemini-embedding-2", min_length=1)
    embedding_dimensions: int = Field(default=768, gt=0)
