"""Amount text → integer cents, exactly (services/money.py)."""

from decimal import Decimal

import pytest

from app.services.money import AmountError, decimal_to_cents, parse_amount_cents


@pytest.mark.parametrize(
    ("text", "cents"),
    [
        ("-2.90", -290),
        ("2.9", 290),
        ("1240.00", 124000),
        ("$1,234.56", 123456),
        ("1,240", 124000),
        ("(12.30)", -1230),
        ("12.30-", -1230),
        ("- 12.30", -1230),
        ("+5", 500),
        ("−3.10", -310),  # Unicode minus sign
        ("1.234,56", 123456),  # comma decimals (fr/es exports)
        ("-12,50", -1250),
        ("1 850,00", 185000),
        ("0.10", 10),
    ],
)
def test_parses_bank_formats(text: str, cents: int) -> None:
    assert parse_amount_cents(text) == cents


@pytest.mark.parametrize(
    "text", ["", "two dollars", "1.2.3", "12.345", "1,23,4", "--5", "12.3.4,5"]
)
def test_rejects_unreadable_or_fractional_cents(text: str) -> None:
    with pytest.raises(AmountError):
        parse_amount_cents(text)


def test_no_float_rounding_drift() -> None:
    # The classic float bug: 0.1 + 0.2 != 0.3. Cents are exact.
    assert parse_amount_cents("0.10") + parse_amount_cents("0.20") == parse_amount_cents("0.30")


def test_decimal_to_cents() -> None:
    assert decimal_to_cents(Decimal("-16.45")) == -1645
    with pytest.raises(AmountError):
        decimal_to_cents(Decimal("1.005"))
