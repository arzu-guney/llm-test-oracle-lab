"""OpenAI provider adapter.

``complete_text`` reads the API key from ``Settings`` only when a call is
made. It returns raw message text. It does not log the key and it does not
execute the message.
"""

from oracle_lab.config import Settings
from oracle_lab.llm.openai_adapter import (
    CompletionClient,
    OpenAICompletionClient,
    require_openai_settings,
    scrub_secret,
)

__all__ = [
    "CompletionClient",
    "OpenAICompletionClient",
    "complete_text",
    "require_openai_settings",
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
    require_openai_settings(settings)
    active = client if client is not None else OpenAICompletionClient(settings)
    return active.complete_text(
        model=settings.llm_model,
        messages=messages,
        response_format=response_format,
        temperature=settings.llm_temperature,
        seed=settings.llm_seed,
    )
