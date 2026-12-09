"""The one interface every AI call goes through (SPEC 3).

Routes ask for an `AiProvider` with `Depends(get_ai_provider)`, so tests
swap in a fake and no test ever calls a paid API (SPEC 11.1). Without an
ANTHROPIC_API_KEY (local dev, CI), the null provider answers "no idea" and
rows simply stay uncategorized. A bring-your-own-key provider can be added
later behind the same interface.
"""

from dataclasses import dataclass
from datetime import date
from typing import Any, Protocol

from app.config import get_settings


@dataclass(frozen=True)
class AiItem:
    id: str
    description: str  # already masked (services/masking.py)
    amount_cents: int
    posted_on: date


@dataclass(frozen=True)
class ReceiptReading:
    """What the AI read off a receipt; None means "couldn't read it"."""

    merchant: str | None
    total: str | None  # as printed, e.g. "42.18"; parsed to cents by the caller
    date: str | None  # YYYY-MM-DD
    payment_method: str | None  # "cash" | "card" | "unknown"
    line_items: list[dict[str, str]]
    raw: dict[str, object]


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    input: dict[str, Any]


@dataclass(frozen=True)
class ChatStep:
    """One model reply in the chat loop (services/chat.py)."""

    text: str  # the visible text (may be empty when only tools were called)
    tool_calls: list[ToolCall]
    content: list[dict[str, Any]]  # the whole assistant message, to send back as history


class AiProvider(Protocol):
    def categorize(self, items: list[AiItem], categories: list[str]) -> dict[str, str]:
        """Item id → one of `categories`. Missing ids mean "don't know"."""
        ...

    def read_receipt(self, jpeg: bytes) -> ReceiptReading | None:
        """Read a cleaned JPEG (services/images.py). None = no reading."""
        ...

    def chat_step(
        self, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> ChatStep | None:
        """One chat model call with tools available. None = the AI is unavailable."""
        ...


class NullProvider:
    def categorize(self, items: list[AiItem], categories: list[str]) -> dict[str, str]:
        return {}

    def read_receipt(self, jpeg: bytes) -> ReceiptReading | None:
        return None

    def chat_step(
        self, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> ChatStep | None:
        return None


def get_ai_provider() -> AiProvider:
    settings = get_settings()
    if not settings.anthropic_api_key:
        return NullProvider()
    from app.ai.anthropic_provider import AnthropicProvider

    return AnthropicProvider(
        settings.anthropic_api_key, settings.ai_model_fast, smart_model=settings.ai_model_smart
    )
