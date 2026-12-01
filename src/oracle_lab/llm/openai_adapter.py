"""OpenAI chat adapter.

The model id, temperature, and seed come from ``Settings``. This module does
not choose a model of its own. It returns provider text and does not execute
anything in that text.
"""

from __future__ import annotations

from typing import Protocol

from oracle_lab.config import Settings
from oracle_lab.llm.errors import MissingCredentialsError, ProviderError


class CompletionClient(Protocol):
    """A test double or a real provider call that returns message text."""

    def complete_text(
        self,
        *,
        model: str,
        messages: list[dict[str, str]],
        response_format: dict[str, object],
        temperature: float | None,
        seed: int | None,
    ) -> str:
        """Return the provider message. Do not execute its contents."""


def require_openai_settings(settings: Settings) -> str:
    """Return the API key or raise before any network call.

    The key is returned to the adapter and is not included in the error text.
    """
    if settings.llm_provider.lower() != "openai":
        raise MissingCredentialsError("ORACLE_LAB_LLM_PROVIDER must be openai")
    if not settings.llm_model.strip():
        raise MissingCredentialsError("ORACLE_LAB_LLM_MODEL is required")
    if settings.llm_api_key is None:
        raise MissingCredentialsError("ORACLE_LAB_LLM_API_KEY is required")
    key = settings.llm_api_key.get_secret_value().strip()
    if not key:
        raise MissingCredentialsError("ORACLE_LAB_LLM_API_KEY is required")
    return key


def scrub_secret(text: str, secret: str | None) -> str:
    """Remove a configured credential from text that might be stored or shown."""
    if secret and secret in text:
        return text.replace(secret, "[redacted]")
    return text


def build_sdk(settings: Settings) -> object:
    """Construct the official OpenAI client from environment-backed settings."""
    from openai import OpenAI

    key = require_openai_settings(settings)
    kwargs: dict[str, object] = {"api_key": key}
    if settings.llm_base_url:
        kwargs["base_url"] = settings.llm_base_url
    return OpenAI(**kwargs)


class OpenAICompletionClient:
    """Call ``chat.completions`` and return the message string.

    Structured output is requested by the caller through ``response_format``.
    If the selected model rejects that format, the adapter raises
    ``ProviderError`` and does not invent a replacement response.
    """

    def __init__(self, settings: Settings, sdk: object | None = None) -> None:
        self._key = require_openai_settings(settings)
        self._sdk = build_sdk(settings) if sdk is None else sdk

    def complete_text(
        self,
        *,
        model: str,
        messages: list[dict[str, str]],
        response_format: dict[str, object],
        temperature: float | None,
        seed: int | None,
    ) -> str:
        payload: dict[str, object] = {
            "model": model,
            "messages": messages,
            "response_format": response_format,
        }
        if temperature is not None:
            payload["temperature"] = temperature
        if seed is not None:
            payload["seed"] = seed
        try:
            response = self._sdk.chat.completions.create(**payload)  # type: ignore[attr-defined]
        except Exception as exc:
            raise ProviderError(self._public_error(exc)) from None
        return self._message_text(response)

    def _public_error(self, exc: Exception) -> str:
        text = scrub_secret(str(exc), self._key)
        lowered = text.lower()
        if "response_format" in lowered or "json_schema" in lowered:
            return f"structured output was rejected by the provider: {text}"
        return f"provider request failed: {text}"

    def _message_text(self, response: object) -> str:
        try:
            message = response.choices[0].message  # type: ignore[attr-defined]
            content = message.content
            refusal = getattr(message, "refusal", None)
        except (AttributeError, IndexError, TypeError):
            raise ProviderError("provider response did not include message text") from None
        if refusal:
            raise ProviderError("provider refused the request")
        if not isinstance(content, str) or not content.strip():
            raise ProviderError("provider returned an empty message")
        return content
