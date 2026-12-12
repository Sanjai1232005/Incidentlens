"""Settings loaded from environment variables and the local .env file."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://incidentlens:change-me@127.0.0.1:5433/incidentlens"

    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    llm_model: str = "anthropic/claude-haiku-5.5"
    # Haiku 5.5 reasons by default at "medium" effort (about half the output limit), and
    # reasoning counts inside max_tokens. One explicit effort for every call keeps runs
    # comparable and leaves room for the answer. One of: none, low, medium, high.
    llm_reasoning_effort: str = "low"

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

    # Approved GitHub issues go to this one repo. Both must be set, else issues are a dry run.
    github_token: str = ""
    github_demo_repo: str = ""  # owner/name

    # HTTP API. "cache-only" (default) never spends: only cached model replies are replayed.
    api_llm_mode: str = "cache-only"  # or "live"
    api_invite_code: str = ""  # if set, starting runs and deciding need X-Invite-Code
    # Comma-separated browser origins allowed to call the API (the deployed UI's URL).
    # Empty: no CORS headers; the local dev UI goes through Vite's proxy instead.
    api_cors_origins: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
