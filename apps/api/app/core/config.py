from decimal import Decimal
from pathlib import Path

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Video Production Studio"
    database_url: str = "postgresql+asyncpg://studio:studio_dev_password@localhost:5432/mother_baby"
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend: str = "redis://localhost:6379/1"
    jwt_secret: str = ""
    openai_api_key: SecretStr = SecretStr("")
    openai_image_model: str = "gpt-image-2.6-flare"
    openai_image_cost_usd: Decimal | None = Field(default=None, ge=0, allow_inf_nan=False)
    elevenlabs_api_key: SecretStr = SecretStr("")
    elevenlabs_model: str = "eleven_multilingual_v2"
    elevenlabs_cost_per_1000_chars_usd: Decimal | None = Field(
        default=None, ge=0, allow_inf_nan=False
    )
    asset_storage_path: Path = Field(
        default=Path("storage/assets"),
        validation_alias=AliasChoices("ASSET_STORAGE_PATH", "LOCAL_STORAGE_ROOT"),
    )
    asset_max_bytes: int = 20 * 1024 * 1024
    auth_cookie_secure: bool = True
    cors_origins: list[str] = ["http://localhost:4173", "http://127.0.0.1:4173"]


settings = Settings()
