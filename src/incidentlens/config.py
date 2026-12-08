"""Settings loaded from environment variables and the local .env file."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://incidentlens:change-me@127.0.0.1:5433/incidentlens"

    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    llm_model: str = "anthropic/claude-haiku-5.5"

    # Budget guard. The project ledger (llm_calls) may never exceed llm_budget_usd, and
    # no call starts if OpenRouter reports less than llm_min_credit_usd left.
    llm_budget_usd: float = 4.00
    llm_min_credit_usd: float = 0.25
    run_max_tokens: int = 150_000
    run_max_tool_calls: int = 12

    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "https://cloud.langfuse.com"

    mcp_token: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
