"""Tests for the M5 exercise. By default they run against YOUR file
(my_detect_subscriptions.py). CI sets SOLUTION=reference to run the same
tests against api/app/services/reports.py, which proves the tests are right.
"""

import os
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "api"))

from app.services.reports import SubInput  # noqa: E402

if os.environ.get("SOLUTION") == "reference":
    from app.services.reports import detect_subscriptions
else:
    from my_detect_subscriptions import detect_subscriptions  # type: ignore[no-redef]


def charge(day: str, cents: int, text: str = "NETFLIX.COM") -> SubInput:
    return SubInput(date.fromisoformat(day), cents, text)


def test_monthly_with_short_and_long_months() -> None:
    found = detect_subscriptions(
        [charge("2026-01-31", -1549), charge("2026-02-28", -1549), charge("2026-03-31", -1599)]
    )
    assert len(found) == 1
    s = found[0]
    assert (s.merchant, s.cadence_days, s.typical_amount_cents, s.count) == (
        "netflix.com",
        30,
        1549,
        3,
    )
    assert (s.last_seen_on, s.next_expected_on) == (date(2026, 3, 31), date(2026, 4, 30))
    assert s.description == "NETFLIX.COM"


def test_seen_once_is_not_a_subscription() -> None:
    assert detect_subscriptions([charge("2026-01-01", -1549)]) == []


def test_gap_more_than_three_days_off() -> None:
    assert detect_subscriptions([charge("2026-01-01", -1549), charge("2026-02-05", -1549)]) == []


def test_all_gaps_must_share_one_cadence() -> None:
    mixed = [charge("2026-01-01", -500), charge("2026-01-08", -500), charge("2026-02-07", -500)]
    assert detect_subscriptions(mixed) == []


def test_amount_more_than_ten_percent_off() -> None:
    assert detect_subscriptions([charge("2026-01-01", -1000), charge("2026-01-31", -1200)]) == []
    assert (
        len(detect_subscriptions([charge("2026-01-01", -1000), charge("2026-01-31", -1100)])) == 1
    )


def test_weekly_and_yearly() -> None:
    gym = [charge(d, -500, "GYM") for d in ("2026-01-01", "2026-01-08", "2026-01-15")]
    assert detect_subscriptions(gym)[0].cadence_days == 7
    prime = [
        charge("2025-03-01", -9900, "AMAZON PRIME"),
        charge("2026-03-02", -9900, "AMAZON PRIME"),
    ]
    assert detect_subscriptions(prime)[0].cadence_days == 365


def test_refunds_and_same_day_charges_are_ignored() -> None:
    assert detect_subscriptions([charge("2026-01-01", 1549), charge("2026-01-31", 1549)]) == []
    assert (
        detect_subscriptions([charge("2026-01-01", -290, "MTA"), charge("2026-01-01", -290, "MTA")])
        == []
    )


def test_store_numbers_dont_split_a_merchant_and_order() -> None:
    found = detect_subscriptions(
        [
            charge("2026-01-05", -1199, "SPOTIFY P1A2B3"),
            charge("2026-02-04", -1199, "SPOTIFY P9Z8Y7"),
            charge("2026-01-10", -1549),
            charge("2026-02-09", -1549),
        ]
    )
    assert [(s.merchant, s.typical_amount_cents) for s in found] == [
        ("netflix.com", 1549),
        ("spotify", 1199),
    ]
