"""Categorization end to end (SPEC 7.2, M4 acceptance criteria).

The AI is a fake that records what it was sent (SPEC 11.1: no test calls a
paid API) and answers from a fixed table.
"""

import csv
from datetime import date
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.ai.provider import AiItem, get_ai_provider
from app.services.builtin_categories import builtin_id
from app.services.categorizer import builtin_rule_specs, categorize
from tests.banking_helpers import FIXTURES, all_transactions, bank_user, import_file, new_account
from tests.conftest import Outbox


class FakeAi:
    """Answers by keyword; records every item it was sent."""

    def __init__(self, answers: dict[str, str] | None = None, fail: bool = False) -> None:
        self.answers = answers or {}
        self.fail = fail
        self.seen: list[AiItem] = []

    def categorize(self, items: list[AiItem], categories: list[str]) -> dict[str, str]:
        self.seen += items
        if self.fail:
            raise RuntimeError("AI is down")
        out = {}
        for item in items:
            for word, name in self.answers.items():
                if word in item.description.casefold() and name in categories:
                    out[item.id] = name
        return out


@pytest.fixture
def fake_ai(app: FastAPI) -> FakeAi:
    ai = FakeAi({"homegoods": "Shopping", "coursera": "Education"})
    app.dependency_overrides[get_ai_provider] = lambda: ai
    return ai


def by_description(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {r["description"]: r for r in rows}


def labeled() -> list[tuple[str, str]]:
    with (FIXTURES / "labeled_transactions.csv").open() as f:
        return [(row["Description"], row["Expected"]) for row in csv.DictReader(f)]


# --- the pipeline ---------------------------------------------------------------


def test_rules_first_then_ai_for_the_rest(
    client: TestClient, outbox: Outbox, fake_ai: FakeAi
) -> None:
    h = bank_user(client, outbox)
    account = new_account(client, h)
    import_file(client, h, account, "labeled_transactions.csv")
    rows = by_description(all_transactions(client, h))
    key_food = rows["KEY FOOD #212 BROOKLYN NY"]
    assert (key_food["category_id"], key_food["category_source"]) == (
        str(builtin_id("groceries")),
        "rule",
    )
    homegoods = rows["HOMEGOODS #0412"]
    assert (homegoods["category_id"], homegoods["category_source"]) == (
        str(builtin_id("shopping")),
        "ai",
    )
    # The AI only saw rows no rule could place.
    assert {i.description for i in fake_ai.seen} == {"HOMEGOODS #0412", "COURSERA.ORG"}


def test_no_person_name_ever_reaches_the_ai(
    client: TestClient, outbox: Outbox, app: FastAPI
) -> None:
    ai = FakeAi()
    app.dependency_overrides[get_ai_provider] = lambda: ai
    h = bank_user(client, outbox)
    account = new_account(client, h)
    lines = [
        "Zelle payment to JANE DOE 88231",
        "VENMO *JOHN SMITH",
        "Cash App*Jane Doe",
        "PAYPAL *JANEDOE",
        "APPLE CASH SENT MONEY TO JANE DOE",
        "TRANSFER TO J DOE",
        "PAYPAL *NETFLIX",
    ]
    data = "Date,Description,Amount\n" + "".join(
        f"2026-11-0{i + 1},{t},-1.00\n" for i, t in enumerate(lines)
    )
    # Without keyword rules, so every line reaches the AI (Zelle → Transfers otherwise).
    from app.services import builtin_categories

    saved = builtin_categories.BUILTIN_RULES[:]
    builtin_categories.BUILTIN_RULES[:] = []  # same list object the categorizer reads
    try:
        import_file(client, h, account, "p2p.csv", data.encode())
    finally:
        builtin_categories.BUILTIN_RULES[:] = saved
    sent = " | ".join(i.description for i in ai.seen)
    assert len(ai.seen) == len(lines)
    for name in ("jane", "doe", "john", "smith", "janedoe"):
        assert name not in sent.casefold()
    assert "PAYPAL *NETFLIX" in sent  # merchants stay readable


def test_ai_failure_leaves_rows_uncategorized(
    client: TestClient, outbox: Outbox, app: FastAPI
) -> None:
    app.dependency_overrides[get_ai_provider] = lambda: FakeAi(fail=True)
    h = bank_user(client, outbox)
    account = new_account(client, h)
    body = import_file(client, h, account, "labeled_transactions.csv")
    assert body["imported"] == 40  # the import itself never fails
    rows = by_description(all_transactions(client, h))
    assert rows["HOMEGOODS #0412"]["category_id"] is None


def test_builtin_rules_are_never_wrong_on_the_labeled_fixture() -> None:
    """Rules must be precise: a row they place has to be right. What they
    can't place goes to the AI. The 85% end-to-end target is measured with the
    real model by scripts/eval_categorizer.py (D-64)."""
    rules = builtin_rule_specs()
    rows = labeled()
    placed = [(d, exp, categorize(d, [], rules)) for d, exp in rows]
    wrong = [(d, exp, got) for d, exp, got in placed if got and got != builtin_id(exp)]
    assert wrong == []
    coverage = sum(1 for *_, got in placed if got) / len(rows)
    assert coverage >= 0.85, f"rules alone place {coverage:.0%}"


# --- corrections and rules --------------------------------------------------------


def test_merchant_correction_recategorizes_its_other_rows(
    client: TestClient, outbox: Outbox, fake_ai: FakeAi
) -> None:
    h = bank_user(client, outbox)
    account = new_account(client, h)
    import_file(client, h, account, "statement_oct_1_15.csv")  # has 4 MTA rides
    mom = client.post(
        "/api/v1/categories", headers=h, json={"name": "Mom", "kind": "transfer"}
    ).json()
    rows = all_transactions(client, h)
    zelle = next(r for r in rows if r["description"].startswith("Zelle"))
    r = client.patch(
        f"/api/v1/transactions/{zelle['id']}", headers=h, json={"category_id": mom["id"]}
    )
    assert r.json()["transaction"]["category_source"] == "user"
    assert r.json()["rule_suggestion"] is None  # no other Zelle-to-Jane rows yet

    ride = next(r for r in rows if r["description"] == "MTA*NYCT PAYGO")
    travel = str(builtin_id("travel"))
    r = client.patch(f"/api/v1/transactions/{ride['id']}", headers=h, json={"category_id": travel})
    suggestion = r.json()["rule_suggestion"]
    assert suggestion == {
        "match_type": "contains",
        "pattern": "mta*nyct paygo",
        "matching_count": 3,
    }
    # "Yes, apply to all from this merchant":
    r = client.post(
        "/api/v1/category-rules",
        headers=h,
        json={"match_type": "contains", "pattern": suggestion["pattern"], "category_id": travel},
    )
    assert r.status_code == 201 and r.json()["recategorized"] == 3
    rides = [t for t in all_transactions(client, h) if t["description"] == "MTA*NYCT PAYGO"]
    assert {t["category_id"] for t in rides} == {travel}
    # Future imports follow the rule too.
    import_file(client, h, account, "statement_oct_10_31.csv")
    rides = [t for t in all_transactions(client, h) if t["description"] == "MTA*NYCT PAYGO"]
    assert len(rides) == 5 and {t["category_id"] for t in rides} == {travel}


def test_hand_made_choices_are_never_overwritten(
    client: TestClient, outbox: Outbox, fake_ai: FakeAi
) -> None:
    h = bank_user(client, outbox)
    account = new_account(client, h)
    import_file(client, h, account, "statement_oct_1_15.csv")
    spotify = next(r for r in all_transactions(client, h) if r["description"] == "SPOTIFY USA")
    fun = str(builtin_id("entertainment"))
    client.patch(f"/api/v1/transactions/{spotify['id']}", headers=h, json={"category_id": fun})
    subs = str(builtin_id("subscriptions"))
    r = client.post(
        "/api/v1/category-rules",
        headers=h,
        json={"match_type": "contains", "pattern": "spotify", "category_id": subs},
    )
    assert r.json()["recategorized"] == 0
    row = next(r for r in all_transactions(client, h) if r["description"] == "SPOTIFY USA")
    assert row["category_id"] == fun


def test_bulk_move_and_uncategorize(client: TestClient, outbox: Outbox, fake_ai: FakeAi) -> None:
    h = bank_user(client, outbox)
    account = new_account(client, h)
    import_file(client, h, account, "statement_oct_1_15.csv")
    mom = client.post("/api/v1/categories", headers=h, json={"name": "Mom"}).json()
    ids = [r["id"] for r in all_transactions(client, h)][:3]
    r = client.post(
        "/api/v1/transactions/bulk-categorize",
        headers=h,
        json={"transaction_ids": ids, "category_id": mom["id"]},
    )
    assert r.json() == {"updated": 3}
    assert len(all_transactions(client, h, category=mom["id"])) == 3
    client.post(
        "/api/v1/transactions/bulk-categorize",
        headers=h,
        json={"transaction_ids": ids[:1], "category_id": None},
    )
    assert ids[0] in {t["id"] for t in all_transactions(client, h, category="none")}


def test_rule_validation_through_the_api(client: TestClient, outbox: Outbox) -> None:
    h = bank_user(client, outbox)
    food = str(builtin_id("food"))
    for pattern, code in [
        ("x" * 201, "rule_pattern_too_long"),
        ("(?=a)b", "rule_pattern_unsupported"),
        ("(a", "rule_pattern_invalid"),
    ]:
        r = client.post(
            "/api/v1/category-rules",
            headers=h,
            json={"match_type": "regex", "pattern": pattern, "category_id": food},
        )
        assert r.status_code == 422 and r.json()["error"]["code"] == code
    r = client.post(
        "/api/v1/category-rules",
        headers=h,
        json={"match_type": "regex", "pattern": "^dos toros", "category_id": food},
    )
    assert r.status_code == 201
    rule_id = r.json()["rule"]["id"]
    assert [x["id"] for x in client.get("/api/v1/category-rules", headers=h).json()] == [rule_id]
    assert client.delete(f"/api/v1/category-rules/{rule_id}", headers=h).status_code == 204


# --- categories ---------------------------------------------------------------------


def test_categories_builtin_and_custom(client: TestClient, outbox: Outbox) -> None:
    h = bank_user(client, outbox)
    listed = client.get("/api/v1/categories", headers=h).json()
    assert len(listed) == 14 and all(c["builtin"] for c in listed)
    assert {c["key"] for c in listed} >= {"food", "transport", "income", "transfer"}
    mom = client.post(
        "/api/v1/categories", headers=h, json={"name": "  Mom ", "kind": "transfer"}
    ).json()
    assert (mom["name"], mom["builtin"], mom["kind"]) == ("Mom", False, "transfer")
    for name in ("mom", "Groceries", "transport"):  # duplicates, or a built-in's name
        r = client.post("/api/v1/categories", headers=h, json={"name": name})
        assert r.status_code == 409 and r.json()["error"]["code"] == "category_exists"
    r = client.patch(f"/api/v1/categories/{builtin_id('food')}", headers=h, json={"name": "Eats"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "category_builtin"
    assert (
        client.patch(f"/api/v1/categories/{mom['id']}", headers=h, json={"name": "Maman"}).json()[
            "name"
        ]
        == "Maman"
    )


def test_deleting_a_category_uncategorizes_its_rows(
    client: TestClient, outbox: Outbox, fake_ai: FakeAi
) -> None:
    h = bank_user(client, outbox)
    account = new_account(client, h)
    import_file(client, h, account, "statement_oct_1_15.csv")
    mom = client.post("/api/v1/categories", headers=h, json={"name": "Mom"}).json()
    client.post(
        "/api/v1/category-rules",
        headers=h,
        json={"match_type": "contains", "pattern": "jane doe", "category_id": mom["id"]},
    )
    assert len(all_transactions(client, h, category=mom["id"])) == 1
    assert client.delete(f"/api/v1/categories/{mom['id']}", headers=h).status_code == 204
    zelle = next(r for r in all_transactions(client, h) if r["description"].startswith("Zelle"))
    assert zelle["category_id"] is None
    assert client.get("/api/v1/category-rules", headers=h).json() == []


def test_categories_and_rules_are_per_user(
    client: TestClient, outbox: Outbox, fake_ai: FakeAi
) -> None:
    a = bank_user(client, outbox, "a@example.com")
    b = bank_user(client, outbox, "b@example.com")
    mom = client.post("/api/v1/categories", headers=a, json={"name": "Mom"}).json()
    assert all(c["builtin"] for c in client.get("/api/v1/categories", headers=b).json())
    # B can't use, rename or delete A's category, or see A's rules.
    r = client.post(
        "/api/v1/category-rules",
        headers=b,
        json={"match_type": "contains", "pattern": "x", "category_id": mom["id"]},
    )
    assert r.status_code == 404
    assert (
        client.patch(f"/api/v1/categories/{mom['id']}", headers=b, json={"name": "x"}).status_code
        == 404
    )
    assert client.delete(f"/api/v1/categories/{mom['id']}", headers=b).status_code == 404
    account = new_account(client, a)
    import_file(client, a, account, "statement_oct_1_15.csv")
    a_tx = all_transactions(client, a)[0]["id"]
    assert (
        client.patch(
            f"/api/v1/transactions/{a_tx}", headers=b, json={"category_id": None}
        ).status_code
        == 404
    )
    r = client.post(
        "/api/v1/transactions/bulk-categorize",
        headers=b,
        json={"transaction_ids": [a_tx], "category_id": None},
    )
    assert r.json() == {"updated": 0}


def test_preview_shows_rule_categories(client: TestClient, outbox: Outbox, fake_ai: FakeAi) -> None:
    from tests.banking_helpers import upload

    h = bank_user(client, outbox)
    account = new_account(client, h)
    rows = upload(client, h, account, "labeled_transactions.csv").json()["rows"]
    assert rows[1]["category_id"] == str(builtin_id("transport"))
    assert date.fromisoformat(rows[1]["posted_on"]) == date(2026, 11, 1)
