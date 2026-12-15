"""Tests for the M12 exercise. By default they run against YOUR file
(my_parse_amount.py). CI sets SOLUTION=reference to run the same tests
against api/app/services/money.py, which proves the tests are right.
"""

import os
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "api"))

from app.services.money import AmountError  # noqa: E402

if os.environ.get("SOLUTION") == "reference":
    from app.services.money import parse_amount_cents
else:
    from my_parse_amount import parse_amount_cents  # type: ignore[no-redef]


@pytest.mark.parametrize(
    ("text", "currency", "minor"),
    [
        # Dollars, as before M12
        ("-12.30", "USD", -1230),
        ("12.30-", "USD", -1230),
        ("(12.30)", "USD", -1230),
        ("−4.00", "USD", -400),
        ("+7", "USD", 700),
        ("$1,234.56", "USD", 123456),
        ("1,234,567.89 USD", "USD", 123456789),
        ("1.500", "USD", 150),
        ("0.10", "USD", 10),
        # Euros
        ("1.234,56", "EUR", 123456),
        ("12,5", "EUR", 1250),
        ("1 234,56 €", "EUR", 123456),
        ("1 234,56 €", "EUR", 123456),
        ("EUR -3.20", "EUR", -320),
        # CFA francs: no decimals
        ("1 500 F CFA", "XOF", 1500),
        ("1.500", "XOF", 1500),
        ("1,500", "XOF", 1500),
        ("1.234.567", "XOF", 1234567),
        ("(3 000 FCFA)", "XOF", -3000),
        ("25000 XOF", "XOF", 25000),
        ("1500,00", "XOF", 1500),
    ],
)
def test_reads_amounts(text: str, currency: str, minor: int) -> None:
    result = parse_amount_cents(text, currency)
    assert result == minor and type(result) is int


@pytest.mark.parametrize(
    ("text", "currency"),
    [
        ("", "USD"),
        ("abc", "USD"),
        ("12.345", "USD"),  # a third decimal: a fraction of a cent
        ("1,23,4", "USD"),
        ("1500.50", "XOF"),  # a franc has no cents
        ("12.5", "XOF"),
        ("0,25", "XOF"),
        ("1.2.3", "EUR"),
    ],
)
def test_refuses_what_it_cannot_read_for_sure(text: str, currency: str) -> None:
    with pytest.raises(AmountError):
        parse_amount_cents(text, currency)


def test_unknown_currency_is_refused() -> None:
    with pytest.raises(ValueError):
        parse_amount_cents("1", "GBP")


def test_default_currency_is_dollars() -> None:
    assert parse_amount_cents("1.500") == 150
