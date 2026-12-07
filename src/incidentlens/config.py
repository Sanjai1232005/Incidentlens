"""Settings loaded from environment variables and the local .env file."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://incidentlens:change-me@localhost:5433/incidentlens"

    openrouter_api_key: str = ""
    llm_model: str = "anthropic/claude-haiku-5.5"

    mcp_token: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
