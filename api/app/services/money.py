"""Turn the amount text a bank prints into integer minor units, exactly.

Banks write the same amount many ways: "-12.30", "(12.30)", "$1,234.56",
"12.30-", "1.234,56", "1 500 F CFA". This module parses them with `Decimal`
(base-10, so "0.10" stays exactly 0.10) and returns an int in the currency's
smallest unit: cents for USD and EUR, whole francs for XOF (M12, D-86).
Floats are never used: `float("0.1") + float("0.2")` is 0.30000000000000004.
"""

import re
from decimal import Decimal, InvalidOperation

from app.services.currency import exponent


class AmountError(ValueError):
    """The text is not an amount we can read with certainty."""


# 1.234,56 / 1234,56 / 12,5 → comma is the decimal separator.
_COMMA_DECIMAL = re.compile(r"^\d{1,3}(\.\d{3})*,\d{1,2}$|^\d+,\d{1,2}$")
_PLAIN = re.compile(r"^\d+(\.\d+)?$")
# 1.500 / 1,500 / 1.234.567: only thousands separators. Used for currencies
# with no decimals (XOF), where "1.500" is fifteen hundred francs, not 1.5.
_THOUSANDS_ONLY = re.compile(r"^\d{1,3}([.,]\d{3})+$")
# Currency marks a bank may print next to the number; longest first.
_MARKS = ("F CFA", "FCFA", "CFA", "XOF", "EUR", "USD", "US$", "$", "€")


def parse_amount_cents(text: str, currency: str = "USD") -> int:
    """Parse one amount cell into minor units of `currency`.

    Raises AmountError for anything ambiguous, and for more decimals than the
    currency has (a cent of a franc doesn't exist).
    """
    places = exponent(currency)
    s = text.replace("−", "-")  # Unicode minus sign
    # Marks first, so a sign after one ("EUR -3.20") is still seen as a sign.
    for mark in _MARKS:
        s = s.replace(mark, "")
    s = s.strip()
    if not s:
        raise AmountError("empty amount")
    negative = False
    if s.startswith("(") and s.endswith(")"):  # accounting style
        negative, s = True, s[1:-1].strip()
    if s.endswith("-"):  # "12.30-"
        negative, s = True, s[:-1].strip()
    if s.startswith("-"):
        negative, s = not negative, s[1:].strip()
    elif s.startswith("+"):
        s = s[1:].strip()
    # Spaces group thousands in French ("1 500"): plain, no-break, narrow no-break.
    s = s.replace(" ", "").replace("\u00a0", "").replace("\u202f", "")
    if places == 0 and _THOUSANDS_ONLY.match(s):
        s = s.replace(".", "").replace(",", "")
    elif _COMMA_DECIMAL.match(s):
        s = s.replace(".", "").replace(",", ".")
    else:
        # Only US thousands separators may remain: 1,234,567.89
        if "," in s and not re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", s):
            raise AmountError(f"unreadable amount {text!r}")
        s = s.replace(",", "")
    if not _PLAIN.match(s):
        raise AmountError(f"unreadable amount {text!r}")
    try:
        value = Decimal(s)
    except InvalidOperation as exc:  # pragma: no cover - the regex already rules this out
        raise AmountError(f"unreadable amount {text!r}") from exc
    minor = value.scaleb(places)
    if minor != minor.to_integral_value():
        raise AmountError(f"more than {places} decimals in {text!r} for {currency}")
    result = int(minor)
    return -result if negative else result


def decimal_to_cents(value: Decimal, currency: str = "USD") -> int:
    """For OFX, whose parser already gives a Decimal."""
    places = exponent(currency)
    minor = value.scaleb(places)
    if minor != minor.to_integral_value():
        raise AmountError(f"more than {places} decimals in {value} for {currency}")
    return int(minor)
