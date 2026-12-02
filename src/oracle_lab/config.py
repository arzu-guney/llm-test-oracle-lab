"""Environment-backed configuration.

Settings are read from process environment variables prefixed with
``ORACLE_LAB_``, and from the ``.env`` file at the repository root when one
exists. An empty process variable does not hide a value in that file.
Nothing in this module embeds a credential.

Do not log a ``Settings`` instance with a standard model dump from a caller
that might add fields later. Use ``redacted_snapshot`` or ``str(settings)``.
Both omit the API key. Do not log a ``ValidationError`` raised while loading
settings: pydantic repeats the rejected input, which may be a credential.

There is no process-wide settings singleton: import time must not read
secrets into a global.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]

_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"

_REDACTED_KEYS = (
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
)


class Settings(BaseSettings):
    """Runtime configuration for later pipeline stages.

    Validation rules:

    - ``llm_api_key`` is optional. A blank value is treated as absent. The key
      is excluded from ``model_dump`` and from ``redacted_snapshot``.
    - ``llm_base_url``, when set, must be an ``http`` or ``https`` URL and
      must not embed a username or password.
    - Sandbox numbers are bounds for a future container runner. Loading them
      does not start a container or enforce isolation.
    - Directory values are kept as given. They are not resolved to absolute
      paths, so a snapshot does not record the local username.
    """

    model_config = SettingsConfigDict(
        env_prefix="ORACLE_LAB_",
        env_file=_ENV_FILE,
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
        case_sensitive=False,
    )

    llm_provider: str = Field(default="unset", min_length=1, max_length=64)
    llm_model: str = Field(default="", max_length=128)
    llm_temperature: float | None = Field(default=None, ge=0, le=2)
    llm_seed: int | None = Field(default=None, ge=0)
    llm_api_key: SecretStr | None = Field(default=None, exclude=True, repr=False)
    llm_base_url: str | None = None
    log_level: LogLevel = "INFO"
    results_dir: Path = Path("results")
    experiments_dir: Path = Path("experiments")
    sandbox_image: str = Field(default="oracle-lab-sandbox:local", min_length=1, max_length=256)
    sandbox_timeout_seconds: int = Field(default=30, gt=0, le=300)
    sandbox_memory_mb: int = Field(default=256, gt=0, le=4096)
    sandbox_cpus: float = Field(default=1, gt=0, le=4)
    sandbox_pids_limit: int = Field(default=64, gt=0, le=256)
    sandbox_network_disabled: bool = True

    @field_validator("llm_api_key", "llm_temperature", "llm_seed", mode="before")
    @classmethod
    def blank_optional_is_absent(cls, value: object) -> object:
        if isinstance(value, str) and value.strip() == "":
            return None
        return value

    @field_validator("llm_base_url", mode="before")
    @classmethod
    def blank_base_url_is_absent(cls, value: object) -> object:
        if isinstance(value, str) and value.strip() == "":
            return None
        return value

    @field_validator("llm_base_url")
    @classmethod
    def base_url_has_no_credentials(cls, value: str | None) -> str | None:
        if value is None:
            return None
        parsed = urlparse(value)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("llm_base_url must be an http or https URL")
        if parsed.username or parsed.password:
            raise ValueError("llm_base_url must not embed credentials")
        return value

    def redacted_snapshot(self) -> dict[str, str]:
        """Return non-secret settings safe to log or store in an experiment record.

        The mapping is an explicit allow-list. It reports whether a key is
        present, never the key itself.
        """
        key_present = self.llm_api_key is not None and bool(self.llm_api_key.get_secret_value())
        snapshot = {
            "llm_provider": self.llm_provider,
            "llm_model": self.llm_model,
            "llm_temperature": "" if self.llm_temperature is None else str(self.llm_temperature),
            "llm_seed": "" if self.llm_seed is None else str(self.llm_seed),
            "llm_base_url": self.llm_base_url or "",
            "llm_key_configured": str(key_present).lower(),
            "log_level": self.log_level,
            "results_dir": self.results_dir.as_posix(),
            "experiments_dir": self.experiments_dir.as_posix(),
            "sandbox_image": self.sandbox_image,
            "sandbox_timeout_seconds": str(self.sandbox_timeout_seconds),
            "sandbox_memory_mb": str(self.sandbox_memory_mb),
            "sandbox_cpus": f"{self.sandbox_cpus:g}",
            "sandbox_pids_limit": str(self.sandbox_pids_limit),
            "sandbox_network_disabled": str(self.sandbox_network_disabled).lower(),
        }
        if tuple(snapshot) != _REDACTED_KEYS:
            raise RuntimeError("redacted snapshot keys drifted from the allow-list")
        return snapshot

    def __repr__(self) -> str:
        return f"Settings({self.redacted_snapshot()!r})"

    def __str__(self) -> str:
        return repr(self)


def load_settings() -> Settings:
    """Load settings from the environment and the repository ``.env`` file."""
    return Settings()
