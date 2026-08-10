from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = Field(default="development", alias="APP_ENV")
    database_url: str = Field(default="sqlite:///./ai_manager.db", alias="DATABASE_URL")
    redis_url: str = Field(default="redis://localhost:6379/0", alias="REDIS_URL")
    secret_key: str = Field(default="dev-change-me", alias="SECRET_KEY")
    backend_public_url: str = Field(default="http://localhost:8000", alias="BACKEND_PUBLIC_URL")
    dashboard_public_url: str = Field(default="http://localhost:3000", alias="DASHBOARD_PUBLIC_URL")
    cors_origins: str = Field(default="http://localhost:3000", alias="CORS_ORIGINS")
    telegram_bot_token: str | None = Field(default=None, alias="TELEGRAM_BOT_TOKEN")
    group_id: str | None = Field(default=None, alias="GROUP_ID")
    openrouter_api_key: str | None = Field(default=None, alias="OPENROUTER_API_KEY")
    openrouter_model: str = Field(default="z-ai/glm-4.5-air:free", alias="OPENROUTER_MODEL")
    openrouter_base_url: str = Field(default="https://openrouter.ai/api/v1", alias="OPENROUTER_BASE_URL")
    ai_manager_v2_enabled: bool = Field(default=True, alias="AI_MANAGER_V2_ENABLED")
    ai_manager_v2_fallback_to_v1: bool = Field(default=False, alias="AI_MANAGER_V2_FALLBACK_TO_V1")
    ai_manager_v2_shadow_mode: bool = Field(default=False, alias="AI_MANAGER_V2_SHADOW_MODE")
    google_sheets_spreadsheet_id: str | None = Field(default=None, alias="GOOGLE_SHEETS_SPREADSHEET_ID")
    google_service_account_json: str | None = Field(default=None, alias="GOOGLE_SERVICE_ACCOUNT_JSON")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    session_ttl_seconds: int = Field(default=8 * 60 * 60, alias="SESSION_TTL_SECONDS")
    seed_demo_catalog: bool = Field(default=True, alias="SEED_DEMO_CATALOG")
    seed_dev_admin: bool = Field(default=True, alias="SEED_DEV_ADMIN")
    local_dev_admin_email: str | None = Field(default=None, alias="LOCAL_DEV_ADMIN_EMAIL")
    local_dev_admin_password: str | None = Field(default=None, alias="LOCAL_DEV_ADMIN_PASSWORD")
    legacy_dev_admin_email: str | None = Field(default=None, alias="DEV_ADMIN_EMAIL")
    legacy_dev_admin_password: str | None = Field(default=None, alias="DEV_ADMIN_PASSWORD")

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", populate_by_name=True)

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def effective_local_admin_email(self) -> str:
        return self.local_dev_admin_email or self.legacy_dev_admin_email or "admin@example.local"

    @property
    def effective_local_admin_password(self) -> str:
        return self.local_dev_admin_password or self.legacy_dev_admin_password or "Admin123!ChangeMe"


@lru_cache
def get_settings() -> Settings:
    return Settings()
