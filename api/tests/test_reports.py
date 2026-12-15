"""Reports match a hand-computed fixture to the cent (M5 "done when").

Hand computation for October 2026 (report_fixture.csv), categories from
the built-in keywords (no AI in tests, so HomeGoods stays Uncategorized):

  Groceries      KEY FOOD           -42.18
  Transport      MTA ×2             -2.90 -2.90          = -5.80
  Shopping       AMAZON -34.99, refund +12.50            = -22.49
  Subscriptions  SPOTIFY            -11.99
  Food           DOS TOROS          -16.45
  Uncategorized  HOMEGOODS          -31.20   (money out → expense)
  Transfers      Zelle -150.00, savings -200.00 → neither spent nor income
  Income         PAYROLL            +1,240.00

  Spent = 42.18 + 5.80 + 22.49 + 11.99 + 16.45 + 31.20 = 130.11
  Net   = 1,240.00 − 130.11 = 1,109.89;  rows in October: 11
"""

from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.services.builtin_categories import builtin_id
from app.services.reports import SubInput, detect_subscriptions, period_range
from tests.banking_helpers import bank_user, import_file, new_account
from tests.conftest import Outbox

OCT = {"period": "month", "on": "2026-10-14"}


@pytest.fixture
def h(client: TestClient, outbox: Outbox) -> dict[str, str]:
    headers = bank_user(client, outbox)
    import_file(client, headers, new_account(client, headers), "report_fixture.csv")
    return headers


def get(client: TestClient, h: dict[str, str], path: str, **params: Any) -> Any:
    r = client.get(f"/api/v1/reports/{path}", headers=h, params=params)
    assert r.status_code == 200, r.text
    return r.json()


def test_month_summary_to_the_cent(client: TestClient, h: dict[str, str]) -> None:
    assert get(client, h, "summary", **OCT) == {
        "start": "2026-10-01",
        "end": "2026-10-31",
        "currency": "USD",
        "spent_cents": 13011,
        "income_cents": 124000,
        "net_cents": 110989,
        "transaction_count": 11,
    }


def test_by_category_to_the_cent(client: TestClient, h: dict[str, str]) -> None:
    body = get(client, h, "by-category", **OCT)
    assert body["total_spent_cents"] == 13011
    got = [(i["category_id"], i["spent_cents"], i["count"]) for i in body["items"]]
    assert got == [
        (str(builtin_id("groceries")), 4218, 1),
        (None, 3120, 1),
        (str(builtin_id("shopping")), 2249, 2),
        (str(builtin_id("food")), 1645, 1),
        (str(builtin_id("subscriptions")), 1199, 1),
        (str(builtin_id("transport")), 580, 2),
    ]


def test_other_periods(client: TestClient, h: dict[str, str]) -> None:
    # Week of Wed Oct 14 = Mon 12 … Sun 18: 34.99 − 12.50 + 11.99 = 34.48
    week = get(client, h, "summary", period="week", on="2026-10-14")
    assert (week["start"], week["end"], week["spent_cents"]) == ("2026-10-12", "2026-10-18", 3448)
    assert get(client, h, "summary", period="day", on="2026-10-03")["spent_cents"] == 580
    # Year: Sept 41.99 + Oct 130.11 + Nov 10.00 = 182.10; income 1,000 + 1,240
    year = get(client, h, "summary", period="year", on="2026-06-01")
    assert (year["spent_cents"], year["income_cents"]) == (18210, 224000)
    custom = get(
        client, h, "summary", period="custom", **{"from": "2026-09-30", "to": "2026-10-01"}
    )
    assert (custom["spent_cents"], custom["income_cents"]) == (4218, 100000)


def test_filters(client: TestClient, h: dict[str, str]) -> None:
    transfers = get(client, h, "summary", type="transfer", **OCT)
    assert (
        transfers["spent_cents"],
        transfers["income_cents"],
        transfers["transaction_count"],
    ) == (0, 0, 2)
    uncategorized = get(client, h, "summary", category="none", **OCT)
    assert (uncategorized["spent_cents"], uncategorized["transaction_count"]) == (3120, 1)
    food = get(client, h, "summary", category=str(builtin_id("food")), **OCT)
    assert food["spent_cents"] == 1645


def test_trend_last_six_months(client: TestClient, h: dict[str, str]) -> None:
    items = get(client, h, "trend", count=6, **OCT)["items"]
    assert [i["start"] for i in items] == [
        "2026-05-01", "2026-06-01", "2026-07-01", "2026-08-01", "2026-09-01", "2026-10-01"
    ]  # fmt: skip
    assert [(i["spent_cents"], i["income_cents"]) for i in items[-2:]] == [
        (4199, 100000),
        (13011, 124000),
    ]
    assert all(i["spent_cents"] == 0 for i in items[:4])
    r = client.get("/api/v1/reports/trend", headers=h, params={"count": 7, **OCT})
    assert r.status_code == 422


def test_top_merchants(client: TestClient, h: dict[str, str]) -> None:
    items = get(client, h, "top-merchants", **OCT)["items"]
    assert [(i["merchant"], i["spent_cents"]) for i in items] == [
        ("key food", 4218),
        ("amazon", 3499),
        ("homegoods", 3120),
        ("dos toros st", 1645),  # "14th" holds a digit, so it is dropped
        ("spotify usa", 1199),
    ]


def test_subscriptions(client: TestClient, h: dict[str, str]) -> None:
    subs = get(client, h, "subscriptions", on="2026-11-03")
    assert subs == [
        {
            "currency": "USD",
            "merchant": "spotify usa",
            "description": "SPOTIFY USA",
            "typical_amount_cents": 1199,
            "cadence_days": 30,
            "last_seen_on": "2026-10-15",
            "next_expected_on": "2026-11-14",
            "count": 2,
        }
    ]


def test_csv_export(client: TestClient, h: dict[str, str]) -> None:
    r = client.get("/api/v1/reports/export", headers=h, params={"format": "csv", **OCT})
    assert r.headers["content-type"].startswith("text/csv")
    assert (
        r.headers["content-disposition"] == 'attachment; filename="sewe-2026-10-01-2026-10-31.csv"'
    )
    assert r.headers["cache-control"] == "no-store"
    lines = r.content.decode("utf-8-sig").splitlines()
    assert lines[0] == "Date,Description,Amount,Category,Account,Currency"
    assert len(lines) == 12
    assert "2026-10-14,AMAZON REFUND AMZN,12.50,Shopping,Checking,USD" in lines
    assert "2026-10-30,HOMEGOODS #0412,-31.20,Uncategorized,Checking,USD" in lines


def test_csv_export_in_french_and_formula_safe(client: TestClient, h: dict[str, str]) -> None:
    client.patch("/api/v1/settings", headers=h, json={"language": "fr"})
    account = client.get("/api/v1/accounts", headers=h).json()[0]["id"]
    import_file(
        client, h, account, "x.csv", b"Date,Description,Amount\n2026-10-31,=HYPERLINK(1),-1.00\n"
    )
    text = client.get(
        "/api/v1/reports/export", headers=h, params={"format": "csv", **OCT}
    ).content.decode("utf-8-sig")
    assert text.splitlines()[0] == "Date,Libellé,Montant,Catégorie,Compte,Devise"
    assert "'=HYPERLINK(1)" in text  # quoted, so a spreadsheet won't run it
    assert "Non classé" in text


def test_pdf_export(client: TestClient, h: dict[str, str]) -> None:
    r = client.get("/api/v1/reports/export", headers=h, params={"format": "pdf", **OCT})
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF") and len(r.content) > 1000


def test_reports_are_per_user(client: TestClient, outbox: Outbox, h: dict[str, str]) -> None:
    other = bank_user(client, outbox, "b@example.com")
    assert get(client, other, "summary", **OCT)["transaction_count"] == 0
    assert get(client, other, "subscriptions") == []


def test_bad_periods(client: TestClient, h: dict[str, str]) -> None:
    r = client.get("/api/v1/reports/summary", headers=h, params={"period": "custom"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "period_dates_required"
    r = client.get(
        "/api/v1/reports/summary",
        headers=h,
        params={"period": "custom", "from": "2026-10-02", "to": "2026-10-01"},
    )
    assert r.json()["error"]["code"] == "period_invalid"
    r = client.get(
        "/api/v1/reports/trend",
        headers=h,
        params={"period": "custom", "from": "2026-10-01", "to": "2026-10-02"},
    )
    assert r.json()["error"]["code"] == "period_invalid"


# --- pure functions ---------------------------------------------------------------


def test_period_ranges() -> None:
    assert period_range("week", date(2026, 10, 18)) == (date(2026, 10, 12), date(2026, 10, 18))
    assert period_range("month", date(2026, 2, 10)) == (date(2026, 2, 1), date(2026, 2, 28))
    assert period_range("month", date(2028, 2, 10))[1] == date(2028, 2, 29)  # leap year
    assert period_range("year", date(2026, 7, 4)) == (date(2026, 1, 1), date(2026, 12, 31))


def sub(day: str, cents: int, text: str = "NETFLIX.COM") -> SubInput:
    return SubInput(date.fromisoformat(day), cents, text)


def test_subscription_rules() -> None:
    monthly = [sub("2026-01-31", -1549), sub("2026-02-28", -1549), sub("2026-03-31", -1599)]
    found = detect_subscriptions(monthly)
    assert [(s.cadence_days, s.typical_amount_cents, s.count) for s in found] == [(30, 1549, 3)]
    assert detect_subscriptions(monthly[:1]) == []  # seen once is not a subscription
    drift = [sub("2026-01-01", -1549), sub("2026-02-05", -1549)]  # 35 days: 5 off
    assert detect_subscriptions(drift) == []
    jump = [sub("2026-01-01", -1000), sub("2026-01-31", -1200)]  # 20% more
    assert detect_subscriptions(jump) == []
    weekly = [
        sub("2026-01-01", -500, "GYM"),
        sub("2026-01-08", -500, "GYM"),
        sub("2026-01-15", -500, "GYM"),
    ]
    assert detect_subscriptions(weekly)[0].cadence_days == 7
    yearly = [sub("2025-03-01", -9900, "AMAZON PRIME"), sub("2026-03-02", -9900, "AMAZON PRIME")]
    assert detect_subscriptions(yearly)[0].cadence_days == 365
    refunds = [sub("2026-01-01", 1549), sub("2026-01-31", 1549)]
    assert detect_subscriptions(refunds) == []
