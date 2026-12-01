"""Provider adapters.

``complete_text`` reads the API key from ``Settings`` only when a call is
made. It returns raw message text. It does not log the key, choose a
different model, or execute the message.
"""

from oracle_lab.config import Settings
from oracle_lab.llm.credentials import require_provider_settings
from oracle_lab.llm.errors import MissingCredentialsError
from oracle_lab.llm.gemini_adapter import GeminiCompletionClient
from oracle_lab.llm.openai_adapter import (
    CompletionClient,
    OpenAICompletionClient,
    require_openai_settings,
    scrub_secret,
)

__all__ = [
    "CompletionClient",
    "GeminiCompletionClient",
    "OpenAICompletionClient",
    "complete_text",
    "require_openai_settings",
    "require_provider_settings",
    "scrub_secret",
]


def complete_text(
    *,
    settings: Settings,
    messages: list[dict[str, str]],
    response_format: dict[str, object],
    client: CompletionClient | None = None,
) -> str:
    """Return one provider message for the supplied chat messages."""
    require_provider_settings(settings)
    active = client if client is not None else _client(settings)
    return active.complete_text(
        model=settings.llm_model,
        messages=messages,
        response_format=response_format,
        temperature=settings.llm_temperature,
        seed=settings.llm_seed,
    )


def _client(settings: Settings) -> CompletionClient:
    provider = settings.llm_provider.strip().lower()
    if provider == "openai":
        return OpenAICompletionClient(settings)
    if provider == "gemini":
        return GeminiCompletionClient(settings)
    raise MissingCredentialsError("ORACLE_LAB_LLM_PROVIDER must be openai or gemini")
