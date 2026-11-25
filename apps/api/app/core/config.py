"""Application configuration (Pydantic Settings).

Environment variables:
  SUPABASE_URL          Supabase project URL
  SUPABASE_ANON_KEY     Supabase anon (public) key
  SUPABASE_SERVICE_ROLE_KEY  Supabase service-role key (backend only, never in browser)
  SUPABASE_JWKS_URL     Supabase Auth JWKS endpoint (defaults to {SUPABASE_URL}/auth/v1/.well-known/jwks.json)
  ENVIRONMENT           development | staging | production
  LOG_LEVEL             debug | info | warning | error
  RETENTION_DAYS        audit log retention (default 90)
  GENERATION_ENABLED    feature flag for LLM plan drafting (default false in Phase 1)
  RETRIEVAL_ONLY        kill switch for generation (default false)
  CURATOR_REQUIRED      require curator approval for plan publish (default true)
"""

from pydantic import Field
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    supabase_url: str = Field(..., alias="SUPABASE_URL")
    supabase_anon_key: str = Field(..., alias="SUPABASE_ANON_KEY")
    supabase_service_role_key: str = Field(..., alias="SUPABASE_SERVICE_ROLE_KEY")
    supabase_jwks_url: str | None = Field(None, alias="SUPABASE_JWKS_URL")

    environment: str = Field("development", alias="ENVIRONMENT")
    log_level: str = Field("info", alias="LOG_LEVEL")
    retention_days: int = Field(90, alias="RETENTION_DAYS")

    generation_enabled: bool = Field(False, alias="GENERATION_ENABLED")
    retrieval_only: bool = Field(False, alias="RETRIEVAL_ONLY")
    curator_required: bool = Field(True, alias="CURATOR_REQUIRED")

    model_config = {"populate_by_name": True, "env_file": ".env", "extra": "ignore"}


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings
