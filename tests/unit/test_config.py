import pytest

from incidentlens.config import Settings


def test_defaults_point_at_local_postgres(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    settings = Settings(_env_file=None)
    assert settings.database_url.startswith("postgresql://")
    assert settings.llm_model == "anthropic/claude-haiku-5.5"


def test_env_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_MODEL", "some/other-model")
    settings = Settings(_env_file=None)
    assert settings.llm_model == "some/other-model"
