from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="CLAIMS_",
        env_file=Path(__file__).resolve().parents[1] / ".env",
        env_file_encoding="utf-8",
    )

    app_name: str = Field(default="Claims AI", min_length=1)
    provider_api_key: SecretStr | None = Field(default=None, repr=False, exclude=True)
    generation_model: str = Field(default="gemini-3.8-flash", min_length=1)
    embedding_model: str = Field(default="gemini-embedding-2", min_length=1)
    embedding_dimensions: int = Field(default=768, gt=0)
