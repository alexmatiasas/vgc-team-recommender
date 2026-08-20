"""Centralized configuration via Pydantic Settings.

Environment variables are loaded from .env files.
Each setting maps to an env var with its section prefix:
    POSTGRES_USER, POSTGRES_PASSWORD, POKEAPI_BASE_URL, etc.

Usage:
    from pipeline.config.settings import settings
    db_url = settings.database_url
"""

from pydantic import Field, computed_field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings — reads env vars with section prefixes.

    Maps to .env file:
        POSTGRES_USER=vgc
        POSTGRES_PASSWORD=vgc_dev_password
        POSTGRES_DB=vgc
        POSTGRES_HOST=localhost
        POSTGRES_PORT=5432
        POKEAPI_BASE_URL=https://pokeapi.co/api/v2
        POKEAPI_RATE_LIMIT_DELAY=0.5
        POKEAPI_REQUEST_TIMEOUT=30
        PIKALYTICS_BASE_URL=https://pikalytics.com
        PIKALYTICS_RATE_LIMIT_DELAY=1.0
        PIKALYTICS_USER_AGENT=VGCRecommender/1.0
        LOG_LEVEL=INFO
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ── Database ───────────────────────────────────────────────────────
    postgres_user: str = Field(default="vgc")
    postgres_password: str = Field(default="vgc_dev_password")
    postgres_db: str = Field(default="vgc")
    postgres_host: str = Field(default="localhost")
    postgres_port: int = Field(default=5432)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def database_url(self) -> str:
        return (
            f"postgresql://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    # ── PokeAPI ────────────────────────────────────────────────────────
    pokeapi_base_url: str = Field(default="https://pokeapi.co/api/v2")
    pokeapi_rate_limit_delay: float = Field(default=0.5)
    pokeapi_request_timeout: int = Field(default=30)

    # ── Pikalytics ─────────────────────────────────────────────────────
    pikalytics_base_url: str = Field(default="https://pikalytics.com")
    pikalytics_rate_limit_delay: float = Field(default=1.0)
    pikalytics_user_agent: str = Field(default="VGCRecommender/1.0")

    # ── Logging ────────────────────────────────────────────────────────
    log_level: str = Field(default="INFO")


settings = Settings()
