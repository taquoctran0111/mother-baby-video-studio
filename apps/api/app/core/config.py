from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Video Production Studio"
    database_url: str = "postgresql+asyncpg://studio:studio_dev_password@localhost:5432/mother_baby"
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend: str = "redis://localhost:6379/1"
    jwt_secret: str = ""
    auth_cookie_secure: bool = True
    cors_origins: list[str] = ["http://localhost:4173", "http://127.0.0.1:4173"]


settings = Settings()
