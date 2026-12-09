"""Claude implementation of AiProvider: categorization with structured outputs.

One request per batch of up to 50 rows to AI_MODEL_FAST (Haiku 5.5) at low
effort: classification doesn't need deep thinking. `output_config.format`
holds the answer to a JSON schema whose `category` is an enum of the user's
category names, so the model can't invent one. Each answer is still checked
(known ids, allowed names), and one bad answer is retried once (SPEC 7.2).
Errors are logged and return "no idea": an import must never fail because
the AI is down. The SDK already retries 429/5xx twice.
"""

import json
import logging
from typing import Any

import anthropic
from anthropic.types import TextBlock

from app.ai.prompts import categorize_v1
from app.ai.provider import AiItem

log = logging.getLogger("sewe.ai")


def _schema(categories: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "results": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string"},
                        "category": {"type": "string", "enum": categories},
                    },
                    "required": ["id", "category"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["results"],
        "additionalProperties": False,
    }


class AnthropicProvider:
    def __init__(self, api_key: str, model: str, client: Any = None) -> None:
        self.model = model
        self.client = client or anthropic.Anthropic(api_key=api_key, timeout=30.0)

    def categorize(self, items: list[AiItem], categories: list[str]) -> dict[str, str]:
        payload = json.dumps(
            [
                {
                    "id": i.id,
                    "date": i.posted_on.isoformat(),
                    "amount_cents": i.amount_cents,
                    "description": i.description,
                }
                for i in items
            ],
            ensure_ascii=False,
        )
        wanted = {i.id for i in items}
        for attempt in (1, 2):
            answer = self._ask(payload, categories)
            if answer is None:
                return {}
            results = {
                r["id"]: r["category"]
                for r in answer
                if r.get("id") in wanted and r.get("category") in categories
            }
            if results or attempt == 2:
                return {k: v for k, v in results.items() if v != "Uncategorized"}
            log.warning("ai_answer_unusable_retrying")
        return {}  # pragma: no cover - the loop always returns

    def _ask(self, payload: str, categories: list[str]) -> list[dict[str, str]] | None:
        try:
            response = self.client.messages.create(
                model=self.model,
                max_tokens=4096,
                system=categorize_v1.SYSTEM,
                messages=[
                    {"role": "user", "content": categorize_v1.user_message(payload, categories)}
                ],
                output_config={
                    "effort": "low",
                    "format": {"type": "json_schema", "schema": _schema(categories)},
                },
            )
        except anthropic.RateLimitError:
            log.warning("ai_rate_limited")
            return None
        except anthropic.APIStatusError as exc:
            log.warning("ai_status_error", extra={"status": exc.status_code})
            return None
        except anthropic.APIConnectionError:
            log.warning("ai_connection_error")
            return None
        if response.stop_reason in ("refusal", "max_tokens"):
            log.warning("ai_stopped", extra={"stop_reason": response.stop_reason})
            return None
        text = next((b.text for b in response.content if isinstance(b, TextBlock)), "")
        try:
            data = json.loads(text)
            results = data["results"]
            return [r for r in results if isinstance(r, dict)]
        except (ValueError, KeyError, TypeError):
            return []  # unusable: the caller retries once
