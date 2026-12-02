"""Configuration tests. No test in this module requires a real API key."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from oracle_lab.config import Settings, load_settings
from oracle_lab.models import ExperimentResult

ENV_KEYS = (
    "ORACLE_LAB_LLM_PROVIDER",
    "ORACLE_LAB_LLM_MODEL",
    "ORACLE_LAB_LLM_TEMPERATURE",
    "ORACLE_LAB_LLM_SEED",
    "ORACLE_LAB_LLM_API_KEY",
    "ORACLE_LAB_LLM_BASE_URL",
    "ORACLE_LAB_LOG_LEVEL",
    "ORACLE_LAB_RESULTS_DIR",
    "ORACLE_LAB_EXPERIMENTS_DIR",
    "ORACLE_LAB_SANDBOX_IMAGE",
    "ORACLE_LAB_SANDBOX_TIMEOUT_SECONDS",
    "ORACLE_LAB_SANDBOX_MEMORY_MB",
    "ORACLE_LAB_SANDBOX_CPUS",
    "ORACLE_LAB_SANDBOX_PIDS_LIMIT",
    "ORACLE_LAB_SANDBOX_NETWORK_DISABLED",
)


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ENV_KEYS:
        monkeypatch.delenv(key, raising=False)


def test_defaults_do_not_require_a_key(clean_env: None) -> None:
    settings = Settings(_env_file=None)
    assert settings.llm_provider == "unset"
    assert settings.llm_api_key is None
    assert settings.sandbox_network_disabled is True
    assert settings.redacted_snapshot()["llm_key_configured"] == "false"


def test_environment_overrides_are_read(clean_env: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ORACLE_LAB_LLM_PROVIDER", "fake")
    monkeypatch.setenv("ORACLE_LAB_LLM_MODEL", "fake-model")
    monkeypatch.setenv("ORACLE_LAB_SANDBOX_TIMEOUT_SECONDS", "45")
    monkeypatch.setenv("ORACLE_LAB_SANDBOX_NETWORK_DISABLED", "false")
    monkeypatch.setenv("ORACLE_LAB_LLM_BASE_URL", "https://models.example.test/v1")

    settings = Settings(_env_file=None)

    assert settings.llm_provider == "fake"
    assert settings.llm_model == "fake-model"
    assert settings.sandbox_timeout_seconds == 45
    assert settings.sandbox_network_disabled is False
    assert settings.llm_base_url == "https://models.example.test/v1"


def test_blank_api_key_is_absent(clean_env: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ORACLE_LAB_LLM_API_KEY", "  ")
    monkeypatch.setenv("ORACLE_LAB_LLM_TEMPERATURE", " ")
    monkeypatch.setenv("ORACLE_LAB_LLM_SEED", "")
    settings = Settings(_env_file=None)
    assert settings.llm_api_key is None
    assert settings.llm_temperature is None
    assert settings.llm_seed is None


def test_api_key_is_omitted_from_logs_and_snapshots(
    clean_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret = "sk-test-secret-value"
    monkeypatch.setenv("ORACLE_LAB_LLM_API_KEY", secret)
    settings = Settings(_env_file=None)

    assert settings.llm_api_key is not None
    assert settings.llm_api_key.get_secret_value() == secret
    assert secret not in repr(settings)
    assert secret not in str(settings)
    assert secret not in str(settings.redacted_snapshot())
    assert secret not in str(settings.model_dump())
    assert "llm_api_key" not in settings.model_dump()
    assert set(settings.redacted_snapshot()) == {
        "llm_provider",
        "llm_model",
        "llm_temperature",
        "llm_seed",
        "llm_base_url",
        "llm_key_configured",
        "log_level",
        "results_dir",
        "experiments_dir",
        "sandbox_image",
        "sandbox_timeout_seconds",
        "sandbox_memory_mb",
        "sandbox_cpus",
        "sandbox_pids_limit",
        "sandbox_network_disabled",
    }


def test_redacted_snapshot_can_be_stored_on_an_experiment(
    clean_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ORACLE_LAB_LLM_API_KEY", "sk-test-secret-value")
    settings = Settings(_env_file=None)
    record = ExperimentResult(
        experiment_id="exp-config",
        task_id="cart-total",
        created_at="2026-12-01T12:00:00Z",
        config_snapshot=settings.redacted_snapshot(),
    )
    assert "sk-test-secret-value" not in record.model_dump_json()
    assert record.config_snapshot["llm_key_configured"] == "true"


def test_invalid_bounds_and_credential_urls_are_rejected(
    clean_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ORACLE_LAB_SANDBOX_TIMEOUT_SECONDS", "0")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)

    monkeypatch.setenv("ORACLE_LAB_SANDBOX_TIMEOUT_SECONDS", "30")
    monkeypatch.setenv("ORACLE_LAB_LLM_BASE_URL", "https://user:secret@example.test/v1")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)

    monkeypatch.setenv("ORACLE_LAB_LLM_BASE_URL", "file:///tmp/local")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_repository_env_file_supplies_a_key_when_the_shell_value_is_empty(
    clean_env: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "ORACLE_LAB_LLM_PROVIDER=gemini\n"
        "ORACLE_LAB_LLM_MODEL=configured-model\n"
        "ORACLE_LAB_LLM_API_KEY=sk-from-dotenv\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("ORACLE_LAB_LLM_API_KEY", "")
    settings = Settings(_env_file=env_file)
    assert settings.llm_provider == "gemini"
    assert settings.llm_model == "configured-model"
    assert settings.llm_api_key is not None
    assert settings.llm_api_key.get_secret_value() == "sk-from-dotenv"
    assert "sk-from-dotenv" not in repr(settings)
    assert settings.redacted_snapshot()["llm_key_configured"] == "true"


def test_load_settings_uses_the_process_environment(
    clean_env: None, monkeypatch: pytest.MonkeyPatch, tmp_path: object
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ORACLE_LAB_LLM_PROVIDER", "fake")
    settings = load_settings()
    assert isinstance(settings, Settings)
    assert settings.llm_provider == "fake"
