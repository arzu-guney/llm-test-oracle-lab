"""Shared credential checks for configured providers.

The key is returned to an adapter. It is not included in error text.
"""

from __future__ import annotations

import re

from oracle_lab.config import Settings
from oracle_lab.llm.errors import MissingCredentialsError, ProviderError

_SUPPORTED = {"openai", "gemini"}
_MODEL_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$")


def require_provider_settings(settings: Settings) -> str:
    """Return the configured API key, or raise before any network call."""
    provider = settings.llm_provider.strip().lower()
    if provider not in _SUPPORTED:
        raise MissingCredentialsError("ORACLE_LAB_LLM_PROVIDER must be openai or gemini")
    if not settings.llm_model.strip():
        raise MissingCredentialsError("ORACLE_LAB_LLM_MODEL is required")
    if settings.llm_api_key is None:
        raise MissingCredentialsError("ORACLE_LAB_LLM_API_KEY is required")
    key = settings.llm_api_key.get_secret_value().strip()
    if not key:
        raise MissingCredentialsError("ORACLE_LAB_LLM_API_KEY is required")
    return key


def checked_model(model: str) -> str:
    """Return a single model id. This does not choose a replacement."""
    cleaned = model.strip()
    if not _MODEL_ID.fullmatch(cleaned):
        raise ProviderError("the configured model identifier is not usable")
    return cleaned
