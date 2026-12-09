"""Claude implementation of AiProvider: categorization with structured outputs.

One request per batch of up to 50 rows to AI_MODEL_FAST (Haiku 5.5) at low
effort: classification doesn't need deep thinking. `output_config.format`
holds the answer to a JSON schema whose `category` is an enum of the user's
category names, so the model can't invent one. Each answer is still checked
(known ids, allowed names), and one bad answer is retried once (SPEC 7.2).
Errors are logged and return "no idea": an import must never fail because
the AI is down. The SDK already retries 429/5xx twice.
"""

import base64
import json
import logging
from typing import Any, cast

import anthropic
from anthropic.types import TextBlock

from app.ai.prompts import categorize_v1, receipt_v1
from app.ai.provider import AiItem, ChatStep, ReceiptReading, ToolCall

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
    def __init__(
        self, api_key: str, model: str, client: Any = None, smart_model: str = "claude-sonnet-5-5"
    ) -> None:
        self.model = model
        self.smart_model = smart_model
        self.client = client or anthropic.Anthropic(api_key=api_key, timeout=60.0)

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

    def read_receipt(self, jpeg: bytes) -> ReceiptReading | None:
        return read_receipt(self, jpeg)

    def chat_step(
        self, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> ChatStep | None:
        return chat_step(self, system, messages, tools)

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


_NULLABLE_TEXT = {"anyOf": [{"type": "string"}, {"type": "null"}]}
RECEIPT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "merchant": _NULLABLE_TEXT,
        "total": _NULLABLE_TEXT,
        "date": {"anyOf": [{"type": "string", "format": "date"}, {"type": "null"}]},
        "payment_method": {"type": "string", "enum": ["cash", "card", "unknown"]},
        "line_items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"description": {"type": "string"}, "amount": {"type": "string"}},
                "required": ["description", "amount"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["merchant", "total", "date", "payment_method", "line_items"],
    "additionalProperties": False,
}


def read_receipt(provider: AnthropicProvider, jpeg: bytes) -> ReceiptReading | None:
    """Claude Sonnet 5.5 reads the photo into RECEIPT_SCHEMA (D-71).

    `fallbacks: "default"` (beta server-side-fallback-2026-07-01) lets the API
    retry a safety refusal on a suitable model inside the same call; a
    refusal that survives it, or any API error, means "no reading", and the
    user fills the form in by hand.
    """
    try:
        response = provider.client.beta.messages.create(
            model=provider.smart_model,
            max_tokens=4096,
            system=receipt_v1.SYSTEM,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": "image/jpeg",
                                "data": base64.standard_b64encode(jpeg).decode(),
                            },
                        },
                        {"type": "text", "text": receipt_v1.USER},
                    ],
                }
            ],
            output_config={
                "effort": "low",
                "format": {"type": "json_schema", "schema": RECEIPT_SCHEMA},
            },
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
    except anthropic.APIError as exc:
        log.warning("ai_receipt_error", extra={"error": type(exc).__name__})
        return None
    if response.stop_reason in ("refusal", "max_tokens"):
        log.warning("ai_receipt_stopped", extra={"stop_reason": response.stop_reason})
        return None
    text = next((getattr(b, "text", "") for b in response.content if b.type == "text"), "")
    try:
        data = json.loads(text)
        items = [
            {"description": str(i["description"]), "amount": str(i["amount"])}
            for i in data.get("line_items", [])
        ]
        return ReceiptReading(
            merchant=data.get("merchant"),
            total=data.get("total"),
            date=data.get("date"),
            payment_method=data.get("payment_method"),
            line_items=items,
            raw=data,
        )
    except (ValueError, KeyError, TypeError, AttributeError):
        log.warning("ai_receipt_unusable")
        return None


def chat_step(
    provider: AnthropicProvider,
    system: str,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]],
) -> ChatStep | None:
    """One call to AI_MODEL_SMART with the report tools.

    `tool_choice` is `auto`: Sonnet 5.5 rejects forced tool use with a 400
    (D-21), so services/chat.py checks for a missing tool call and retries.
    Errors and refusals return None; the chat then says the AI is unavailable.
    """
    try:
        response = provider.client.messages.create(
            model=provider.smart_model,
            max_tokens=2048,
            system=system,
            messages=cast(Any, messages),  # plain dicts: the SDK's TypedDicts are stricter
            tools=cast(Any, tools),
            tool_choice={"type": "auto"},
            output_config={"effort": "low"},
        )
    except anthropic.APIError as exc:
        log.warning("ai_chat_error", extra={"error": type(exc).__name__})
        return None
    if response.stop_reason in ("refusal", "max_tokens"):
        log.warning("ai_chat_stopped", extra={"stop_reason": response.stop_reason})
        return None
    content = [block.model_dump(exclude_none=True) for block in response.content]
    text = "".join(b["text"] for b in content if b.get("type") == "text")
    calls = [
        ToolCall(b["id"], b["name"], b.get("input", {}))
        for b in content
        if b.get("type") == "tool_use"
    ]
    return ChatStep(text=text, tool_calls=calls, content=content)
