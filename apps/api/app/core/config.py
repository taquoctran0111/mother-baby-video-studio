from decimal import Decimal
from pathlib import Path

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

REPOSITORY_ROOT = next(
    (
        parent
        for parent in Path(__file__).resolve().parents
        if (parent / "pnpm-workspace.yaml").is_file()
    ),
    Path.cwd(),
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Video Production Studio"
    database_url: str = "postgresql+asyncpg://studio:studio_dev_password@localhost:5432/mother_baby"
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend: str = "redis://localhost:6379/1"
    jwt_secret: str = ""
    openai_api_key: SecretStr = SecretStr("")
    openai_text_model: str = "gpt-4o-mini"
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
    video_schema_path: Path = REPOSITORY_ROOT / "packages/video-contracts/video-spec.schema.json"
    video_engine_cli: Path = REPOSITORY_ROOT / "apps/video-engine/dist/cli.js"
    render_storage_path: Path = Path("storage/renders")
    render_timeout_seconds: int = Field(default=3600, gt=0)
    render_cost_per_minute_usd: Decimal | None = Field(default=None, ge=0, allow_inf_nan=False)
    render_engine_version: str = "0.1.0"
    video_engine_root: Path = REPOSITORY_ROOT
    ffprobe_executable: str = "ffprobe"
    auth_cookie_secure: bool = True
    cors_origins: list[str] = ["http://localhost:4173", "http://127.0.0.1:4173"]


settings = Settings()
