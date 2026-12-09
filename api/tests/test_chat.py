"""The AI chat end to end (M7 "done when"), with a scripted model.

`ScriptedAi` plays a recorded model: it returns pre-written steps (tool calls,
then text) and records what it was sent. No test calls a paid API. The scripts
are written by hand, so these tests prove the loop, the tools and the checks;
whether the real model behaves is the live eval (`scripts/eval_chat.py`, Q23).
"""

import json
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.ai.chat_tools import TOOLS
from app.ai.prompts import chat_v1
from app.ai.provider import AiItem, ChatStep, ReceiptReading, ToolCall, get_ai_provider
from app.services import chat as chat_svc
from app.services.report_text import money
from tests.banking_helpers import bank_user, import_file, new_account
from tests.conftest import Outbox

QUERY = {"period": "month", "on": "2026-10-14"}  # as the Reports endpoints take it
OCT = {**QUERY, "from": None, "to": None}  # as the chat tools take it (all required)


def call(name: str, **args: Any) -> ChatStep:
    block = {"type": "tool_use", "id": f"tu_{uuid.uuid4().hex[:8]}", "name": name, "input": args}
    return ChatStep("", [ToolCall(block["id"], name, args)], [block])


def say(text: str) -> ChatStep:
    return ChatStep(text, [], [{"type": "text", "text": text}])


class ScriptedAi:
    def __init__(self, *steps: ChatStep | None) -> None:
        self.steps = list(steps)
        self.requests: list[list[dict[str, Any]]] = []
        self.system: str = ""

    def chat_step(
        self, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> ChatStep | None:
        self.system = system
        self.requests.append(json.loads(json.dumps(messages)))  # a snapshot
        assert tools == TOOLS
        return self.steps.pop(0)

    # The import's background step also asks the provider.
    def categorize(self, items: list[AiItem], categories: list[str]) -> dict[str, str]:
        return {}

    def read_receipt(self, jpeg: bytes) -> ReceiptReading | None:
        return None


@pytest.fixture
def h(client: TestClient, outbox: Outbox) -> dict[str, str]:
    headers = bank_user(client, outbox)
    import_file(client, headers, new_account(client, headers), "report_fixture.csv")
    return headers


def script(app: FastAPI, *steps: ChatStep | None) -> ScriptedAi:
    ai = ScriptedAi(*steps)
    app.dependency_overrides[get_ai_provider] = lambda: ai
    return ai


def ask(client: TestClient, h: dict[str, str], message: str) -> list[dict[str, Any]]:
    r = client.post("/api/v1/chat", headers=h, json={"message": message})
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/event-stream")
    assert r.headers["cache-control"] == "no-store"
    events = [json.loads(line[6:]) for line in r.text.split("\n\n") if line.startswith("data: ")]
    assert events[-1] == {"type": "done"}
    return events[:-1]


def tool_result(ai: ScriptedAi, request: int = 1) -> dict[str, Any]:
    last = ai.requests[request][-1]["content"][0]
    assert last["type"] == "tool_result"
    parsed: dict[str, Any] = json.loads(last["content"])
    return parsed


def test_answer_quotes_the_same_figures_as_reports(
    client: TestClient, app: FastAPI, h: dict[str, str]
) -> None:
    report = client.get("/api/v1/reports/summary", headers=h, params=QUERY).json()
    spent, income = report["spent_cents"], report["income_cents"]
    ai = script(
        app,
        call("get_period_summary", **OCT),
        say(f"In October you spent {money(spent, 'en')} and earned {money(income, 'en')}."),
    )
    events = ask(client, h, "How much did I spend in October?")
    assert events == [
        {"type": "tool", "name": "get_period_summary"},
        {"type": "answer", "text": "In October you spent $130.11 and earned $1,240.00."},
    ]
    result = tool_result(ai)
    assert result["spent"] == {"amount_cents": spent, "display": "$130.11"}
    assert result["net"]["amount_cents"] == report["net_cents"]
    assert result["transaction_count"] == report["transaction_count"]


def test_every_tool_matches_its_report_endpoint_to_the_cent(
    client: TestClient, app: FastAPI, h: dict[str, str]
) -> None:
    by_cat = client.get("/api/v1/reports/by-category", headers=h, params=QUERY).json()
    trend = client.get("/api/v1/reports/trend", headers=h, params=QUERY).json()
    merchants = client.get("/api/v1/reports/top-merchants", headers=h, params=QUERY).json()
    subs = client.get("/api/v1/reports/subscriptions", headers=h).json()
    ai = script(
        app,
        call("get_spending_by_category", **OCT),
        call("get_trend", period="month", on="2026-10-14", count=6),
        call("get_top_merchants", **OCT, limit=5),
        call("get_subscriptions"),
        call("get_category_list"),
        say("Done."),
    )
    ask(client, h, "Give me an overview")
    cats = tool_result(ai, 1)
    assert cats["total_spent"]["amount_cents"] == by_cat["total_spent_cents"]
    assert [c["spent"]["amount_cents"] for c in cats["categories"]] == [
        i["spent_cents"] for i in by_cat["items"]
    ]
    assert "Groceries" in [c["category"] for c in cats["categories"]]
    points = tool_result(ai, 2)["points"]
    assert [(p["spent"]["amount_cents"], p["income"]["amount_cents"]) for p in points] == [
        (p["spent_cents"], p["income_cents"]) for p in trend["items"]
    ]
    assert [m["spent"]["amount_cents"] for m in tool_result(ai, 3)["merchants"]] == [
        m["spent_cents"] for m in merchants["items"]
    ]
    got = tool_result(ai, 4)["subscriptions"]
    assert [s["typical_amount"]["amount_cents"] for s in got] == [
        s["typical_amount_cents"] for s in subs
    ]
    assert "Groceries" in tool_result(ai, 5)["categories"]


def test_an_invented_number_is_corrected_once_then_blocked(
    client: TestClient, app: FastAPI, h: dict[str, str]
) -> None:
    ai = script(
        app,
        call("get_period_summary", **OCT),
        say("You spent $131.00 in October."),  # invented
        say("You spent about $131.00."),  # still invented after the correction
    )
    events = ask(client, h, "How much did I spend in October?")
    assert events == [{"type": "tool", "name": "get_period_summary"}, {"type": "unverified"}]
    correction = ai.requests[2][-1]["content"]
    assert "$131.00" in correction and "display" in correction
    # Nothing the model said is stored or shown; the history says "unverified".
    items = client.get("/api/v1/chat/history", headers=h).json()["items"]
    assert [(m["role"], m["content"], m["status"]) for m in items] == [
        ("user", "How much did I spend in October?", "ok"),
        ("assistant", "", "unverified"),
    ]


def test_a_corrected_answer_is_accepted(
    client: TestClient, app: FastAPI, h: dict[str, str]
) -> None:
    script(
        app,
        call("get_period_summary", **OCT),
        say("You spent $130 in October."),  # rounded: not a tool figure
        say("You spent $130.11 in October."),
    )
    assert ask(client, h, "How much did I spend in October?")[-1] == {
        "type": "answer",
        "text": "You spent $130.11 in October.",
    }


def test_a_money_question_answered_without_tools_is_sent_back_once(
    client: TestClient, app: FastAPI, h: dict[str, str]
) -> None:
    ai = script(
        app,
        say("I think you spend quite a lot."),  # no tool call
        call("get_period_summary", **OCT),
        say("You spent $130.11."),
    )
    events = ask(client, h, "How much did I spend in October?")
    assert events[-1]["type"] == "answer"
    assert ai.requests[1][-1] == {"role": "user", "content": chat_v1.CORRECTION_TOOLS}
    assert len(ai.requests) == 3


def test_a_general_question_needs_no_tools(
    client: TestClient, app: FastAPI, h: dict[str, str]
) -> None:
    ai = script(app, say("Hello! Ask me about your spending."))
    assert ask(client, h, "Hello")[-1]["type"] == "answer"
    assert len(ai.requests) == 1


def test_bad_tool_arguments_go_back_to_the_model_as_an_error(
    client: TestClient, app: FastAPI, h: dict[str, str]
) -> None:
    ai = script(
        app,
        call("get_period_summary", period="decade", on=None, **{"from": None, "to": None}),
        say("I couldn't look that up."),
    )
    ask(client, h, "How much did I spend this decade?")
    block = ai.requests[1][-1]["content"][0]
    assert block["is_error"] is True and "period" in block["content"]


def test_without_ai_the_chat_says_so_and_stores_nothing(
    client: TestClient, app: FastAPI, h: dict[str, str]
) -> None:
    script(app, None)
    assert ask(client, h, "How much did I spend?") == [{"type": "error", "code": "ai_unavailable"}]
    assert client.get("/api/v1/chat/history", headers=h).json() == {"items": []}


def test_the_model_runs_out_of_steps(client: TestClient, app: FastAPI, h: dict[str, str]) -> None:
    script(app, *[call("get_category_list") for _ in range(chat_svc.MAX_STEPS)])
    assert ask(client, h, "Tell me everything")[-1] == {"type": "error", "code": "ai_unavailable"}


def test_answers_and_figures_follow_the_users_language(
    client: TestClient, app: FastAPI, h: dict[str, str]
) -> None:
    client.patch("/api/v1/settings", headers=h, json={"language": "fr"})
    ai = script(
        app,
        call("get_spending_by_category", **OCT),
        say("Vous avez dépensé 130,11 $ en octobre."),
    )
    events = ask(client, h, "Combien ai-je dépensé en octobre ?")
    assert events[-1]["type"] == "answer"
    assert "French" in ai.system
    cats = tool_result(ai)
    assert cats["total_spent"]["display"] == money(13011, "fr")
    assert "Courses" in [c["category"] for c in cats["categories"]]  # built-in, translated


def test_history_is_kept_ordered_capped_and_clearable(
    client: TestClient, app: FastAPI, h: dict[str, str]
) -> None:
    script(app, *[say(f"answer {i}") for i in range(30)])
    for i in range(30):
        ask(client, h, f"hello {i}")
    items = client.get("/api/v1/chat/history", headers=h).json()["items"]
    assert len(items) == chat_svc.KEEP_MESSAGES == 50
    assert items[0]["content"] == "hello 5" and items[-1]["content"] == "answer 29"
    assert client.delete("/api/v1/chat/history", headers=h).status_code == 204
    assert client.get("/api/v1/chat/history", headers=h).json() == {"items": []}


def test_the_model_sees_recent_history_as_plain_text(
    client: TestClient, app: FastAPI, h: dict[str, str]
) -> None:
    ai = script(app, say("first answer"), say("second answer"))
    ask(client, h, "hello one")
    ask(client, h, "hello two")
    assert ai.requests[1] == [
        {"role": "user", "content": "hello one"},
        {"role": "assistant", "content": "first answer"},
        {"role": "user", "content": "hello two"},
    ]


def test_daily_limit_survives_clearing_the_history(
    client: TestClient, app: FastAPI, h: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(chat_svc, "DAILY_QUESTIONS", 3)
    script(app, *[say("ok") for _ in range(3)])
    for _ in range(3):
        ask(client, h, "hi")
    client.delete("/api/v1/chat/history", headers=h)  # clearing must not reset the count
    r = client.post("/api/v1/chat", headers=h, json={"message": "one more"})
    assert r.status_code == 429 and r.json()["error"]["code"] == "chat_limit"
    # The next day starts fresh (the clock moves a day).


def test_users_never_see_each_others_data(
    client: TestClient, app: FastAPI, outbox: Outbox, h: dict[str, str]
) -> None:
    other = bank_user(client, outbox, "kim@example.com")  # has no transactions
    script(app, say("hi"), call("get_period_summary", **OCT), say("You spent $0.00."))
    ask(client, h, "hi")
    ai = script(app, call("get_period_summary", **OCT), say("You spent $0.00."))
    ask(client, other, "How much did I spend in October?")
    assert tool_result(ai)["spent"]["amount_cents"] == 0
    assert client.get("/api/v1/chat/history", headers=other).json()["items"][0]["content"] == (
        "How much did I spend in October?"
    )
    assert len(client.get("/api/v1/chat/history", headers=h).json()["items"]) == 2


def test_merchant_names_are_masked_before_the_model_sees_them(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    from app.ai import chat_tools
    from app.services.reports import MerchantTotal

    monkeypatch.setattr(chat_tools.reports, "load_rows", lambda *a, **k: [])
    monkeypatch.setattr(
        chat_tools.reports,
        "top_merchants",
        lambda rows, limit: [MerchantTotal("zelle payment to jane doe", 15000, 1)],
    )
    user = SimpleNamespace(id=uuid.uuid4())
    out = chat_tools.run_tool(
        None,  # type: ignore[arg-type]
        user,  # type: ignore[arg-type]
        "en",
        "get_top_merchants",
        {"period": "month", "on": "2026-10-14", "from": None, "to": None, "limit": 3},
    )
    assert out["merchants"][0]["merchant"] == "zelle payment to [PERSON]"
    assert "jane" not in json.dumps(out).lower()


def test_tools_are_strict_and_fully_required() -> None:
    for tool in TOOLS:
        schema = tool["input_schema"]
        assert tool["strict"] is True
        assert schema["additionalProperties"] is False
        assert schema["required"] == list(schema["properties"])


def test_chat_needs_a_signed_in_user_with_two_factor(client: TestClient) -> None:
    assert client.post("/api/v1/chat", json={"message": "hi"}).status_code == 401
    assert client.get("/api/v1/chat/history").status_code == 401


def test_question_is_validated(client: TestClient, h: dict[str, str]) -> None:
    for bad in ("", "x" * 501):
        assert client.post("/api/v1/chat", headers=h, json={"message": bad}).status_code == 422


@pytest.fixture(autouse=True)
def _reset_overrides(app: FastAPI) -> Iterator[None]:
    yield
    app.dependency_overrides.pop(get_ai_provider, None)
