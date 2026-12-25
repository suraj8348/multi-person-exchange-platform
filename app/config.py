"""App settings read from environment variables or .env."""

from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Multi-Person Exchange Platform"
    app_version: str = "1.0.0"
    # Use SQLite by default for easy local runs; pass MySQL URL in Docker/prod
    database_url: str = "sqlite:///./exchange.db"
    sql_echo: bool = False
    auto_create_tables: bool = True
    auto_seed: bool = True
    allow_demo_reset: bool = True
    exchange_ttl_minutes: int = 30
    # Change JWT_SECRET_KEY in production via environment variable or .env
    jwt_secret_key: str = "dev-only-secret-change-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 120
    default_max_cycle_length: int = 3
    max_allowed_cycle_length: int = 5


@lru_cache
def get_settings() -> Settings:
    return Settings()
