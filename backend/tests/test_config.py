from __future__ import annotations

from collections.abc import Callable

import pytest
from pydantic import ValidationError

from app.core.config import ConfigurationError, Settings, load_settings

SettingsFactory = Callable[..., Settings]


@pytest.mark.parametrize("token", ["change-me", "short-token"])
def test_production_rejects_weak_tokens(make_settings: SettingsFactory, token: str) -> None:
    with pytest.raises(ValidationError, match="at least 32 characters"):
        make_settings(environment="production", api_token=token)


def test_empty_token_rejected(make_settings: SettingsFactory) -> None:
    with pytest.raises(ValidationError, match="must not be empty"):
        make_settings(api_token="   ")


def test_unknown_model_rejected(make_settings: SettingsFactory) -> None:
    with pytest.raises(ValidationError, match="unknown model"):
        make_settings(enabled_models=["musetalk", "latentsync"])


def test_default_model_must_be_enabled(make_settings: SettingsFactory) -> None:
    with pytest.raises(ValidationError, match="DEFAULT_MODEL"):
        make_settings(default_model="other")


def test_token_is_hidden_in_repr(make_settings: SettingsFactory, api_token: str) -> None:
    settings = make_settings()
    assert api_token not in repr(settings)
    assert api_token not in str(settings.model_dump())


def test_missing_token_gives_readable_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LIPSYNC_API_TOKEN", raising=False)
    with pytest.raises(ConfigurationError, match=r"LIPSYNC_API_TOKEN: Field required"):
        load_settings(env_file=None)


def test_config_error_never_contains_the_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LIPSYNC_ENVIRONMENT", "production")
    monkeypatch.setenv("LIPSYNC_API_TOKEN", "weak-secret-value")
    monkeypatch.setenv("LIPSYNC_SIGNING_SECRET", "s" * 40)
    with pytest.raises(ConfigurationError) as info:
        load_settings(env_file=None)
    assert "at least 32 characters" in str(info.value)
    assert "weak-secret-value" not in str(info.value)


def test_reads_environment_variables(monkeypatch: pytest.MonkeyPatch, api_token: str) -> None:
    monkeypatch.setenv("LIPSYNC_API_TOKEN", api_token)
    monkeypatch.setenv("LIPSYNC_SIGNING_SECRET", "s" * 40)
    monkeypatch.setenv("LIPSYNC_CORS_ORIGINS", '["http://a.test", "http://b.test"]')
    monkeypatch.setenv("LIPSYNC_MAX_VIDEO_BYTES", "1024")
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings.cors_origins == ["http://a.test", "http://b.test"]
    assert settings.max_video_bytes == 1024
    assert settings.api_token.get_secret_value() == api_token
