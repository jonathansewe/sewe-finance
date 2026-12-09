"""The one interface every AI call goes through (SPEC 3).

Routes ask for an `AiProvider` with `Depends(get_ai_provider)`, so tests
swap in a fake and no test ever calls a paid API (SPEC 11.1). Without an
ANTHROPIC_API_KEY (local dev, CI), the null provider answers "no idea" and
rows simply stay uncategorized. A bring-your-own-key provider can be added
later behind the same interface.
"""

from dataclasses import dataclass
from datetime import date
from typing import Protocol

from app.config import get_settings


@dataclass(frozen=True)
class AiItem:
    id: str
    description: str  # already masked (services/masking.py)
    amount_cents: int
    posted_on: date


class AiProvider(Protocol):
    def categorize(self, items: list[AiItem], categories: list[str]) -> dict[str, str]:
        """Item id → one of `categories`. Missing ids mean "don't know"."""
        ...


class NullProvider:
    def categorize(self, items: list[AiItem], categories: list[str]) -> dict[str, str]:
        return {}


def get_ai_provider() -> AiProvider:
    settings = get_settings()
    if not settings.anthropic_api_key:
        return NullProvider()
    from app.ai.anthropic_provider import AnthropicProvider

    return AnthropicProvider(settings.anthropic_api_key, settings.ai_model_fast)
