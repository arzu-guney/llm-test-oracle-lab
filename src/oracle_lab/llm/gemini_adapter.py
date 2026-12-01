"""Gemini Developer API adapter.

The model id comes from ``Settings``. This module does not choose a model,
switch to Vertex AI, or retry a rejected request. It returns provider text
and does not execute anything in that text.
"""

from __future__ import annotations

from oracle_lab.config import Settings
from oracle_lab.llm.credentials import checked_model, require_provider_settings
from oracle_lab.llm.errors import MissingCredentialsError, ProviderError
from oracle_lab.llm.openai_adapter import scrub_secret


def require_gemini_settings(settings: Settings) -> str:
    """Return the Gemini API key or raise before any network call."""
    key = require_provider_settings(settings)
    if settings.llm_provider.strip().lower() != "gemini":
        raise MissingCredentialsError("ORACLE_LAB_LLM_PROVIDER must be gemini")
    return key


def build_sdk(settings: Settings) -> object:
    """Construct the official Gemini client from environment-backed settings.

    ``vertexai`` is false so an ambient Vertex setting cannot move the call
    onto a billed Google Cloud project. Retries are disabled.
    """
    from google import genai
    from google.genai import types

    key = require_gemini_settings(settings)
    http_options = types.HttpOptions(
        retry_options=types.HttpRetryOptions(attempts=1),
    )
    if settings.llm_base_url:
        http_options.base_url = settings.llm_base_url
    return genai.Client(
        api_key=key,
        vertexai=False,
        http_options=http_options,
    )


class GeminiCompletionClient:
    """Call ``models.generate_content`` and return the message string.

    Structured JSON is required. If the selected model rejects that format,
    the adapter raises ``ProviderError`` and does not send an unstructured
    request or a different model.
    """

    def __init__(self, settings: Settings, sdk: object | None = None) -> None:
        self._key = require_gemini_settings(settings)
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
        selected = checked_model(model)
        schema = _schema(response_format)
        system, contents = _contents(messages)
        config = _config(system, schema, temperature, seed)
        try:
            response = self._sdk.models.generate_content(  # type: ignore[attr-defined]
                model=selected,
                contents=contents,
                config=config,
            )
        except ProviderError:
            raise
        except Exception as exc:
            raise ProviderError(self._public_error(exc)) from None
        return _message_text(response)

    def _public_error(self, exc: Exception) -> str:
        text = scrub_secret(str(exc), self._key)
        if _rate_limited(exc, text):
            return f"provider rate limit reached and was not retried: {text}"
        lowered = text.lower()
        if _structured_rejection(lowered):
            return f"structured output was rejected by the provider: {text}"
        if _invalid_model(exc, lowered):
            return f"provider rejected the model identifier: {text}"
        return f"provider request failed: {text}"


def _schema(response_format: dict[str, object]) -> dict[str, object]:
    wrapper = response_format.get("json_schema")
    schema = wrapper.get("schema") if isinstance(wrapper, dict) else None
    if response_format.get("type") != "json_schema" or not isinstance(schema, dict):
        raise ProviderError(
            "structured output was rejected by the provider: response schema is missing"
        )
    return schema


def _contents(messages: list[dict[str, str]]) -> tuple[str, str]:
    system: list[str] = []
    user: list[str] = []
    for message in messages:
        role = message.get("role")
        content = message.get("content")
        if not isinstance(content, str) or not content.strip():
            raise ProviderError("provider request was not sent")
        if role == "system":
            system.append(content)
        elif role == "user":
            user.append(content)
        else:
            raise ProviderError("provider request was not sent")
    if not user:
        raise ProviderError("provider request was not sent")
    return "\n\n".join(system), "\n\n".join(user)


def _config(
    system: str,
    schema: dict[str, object],
    temperature: float | None,
    seed: int | None,
) -> object:
    from google.genai import types

    payload: dict[str, object] = {
        "response_mime_type": "application/json",
        "response_json_schema": schema,
        "automatic_continuation": False,
    }
    if system:
        payload["system_instruction"] = system
    if temperature is not None:
        payload["temperature"] = temperature
    if seed is not None:
        payload["seed"] = seed
    return types.GenerateContentConfig(**payload)


def _message_text(response: object) -> str:
    try:
        content = response.text  # type: ignore[attr-defined]
    except (AttributeError, TypeError, ValueError):
        raise ProviderError("provider response did not include message text") from None
    if not isinstance(content, str) or not content.strip():
        raise ProviderError("provider returned an empty message")
    return content


def _rate_limited(exc: Exception, text: str) -> bool:
    code = getattr(exc, "code", None)
    status = str(getattr(exc, "status", "") or "").upper()
    lowered = text.lower()
    return (
        code == 429
        or status == "RESOURCE_EXHAUSTED"
        or "rate limit" in lowered
        or "resource_exhausted" in lowered
    )


def _structured_rejection(lowered: str) -> bool:
    markers = (
        "response_json_schema",
        "response_schema",
        "response_mime_type",
        "json_schema",
        "structured output",
    )
    return any(marker in lowered for marker in markers)


def _invalid_model(exc: Exception, lowered: str) -> bool:
    code = getattr(exc, "code", None)
    status = str(getattr(exc, "status", "") or "").upper()
    if code == 404 or status == "NOT_FOUND":
        return True
    return "invalid model" in lowered or ("model" in lowered and "not found" in lowered)
