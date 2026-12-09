"""Turn the amount text a bank prints into integer cents, exactly.

Banks write the same amount many ways: "-12.30", "(12.30)", "$1,234.56",
"12.30-", "1.234,56". This module parses them with `Decimal` (base-10, so
"0.10" stays exactly 0.10) and returns cents as an int. Floats are never
used: `float("0.1") + float("0.2")` is 0.30000000000000004.
"""

import re
from decimal import Decimal, InvalidOperation


class AmountError(ValueError):
    """The text is not an amount we can read with certainty."""


# 1.234,56 / 1234,56 / 12,5 → comma is the decimal separator.
_COMMA_DECIMAL = re.compile(r"^\d{1,3}(\.\d{3})*,\d{1,2}$|^\d+,\d{1,2}$")
_PLAIN = re.compile(r"^\d+(\.\d+)?$")


def parse_amount_cents(text: str) -> int:
    """Parse one amount cell. Raises AmountError for anything ambiguous."""
    s = text.strip().replace("−", "-")  # Unicode minus sign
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
    s = s.replace("$", "").replace("USD", "").replace(" ", "").replace(" ", "")
    if _COMMA_DECIMAL.match(s):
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
    cents = value * 100
    if cents != cents.to_integral_value():
        raise AmountError(f"more than 2 decimals in {text!r}")
    result = int(cents)
    return -result if negative else result


def decimal_to_cents(value: Decimal) -> int:
    """For OFX, whose parser already gives a Decimal."""
    cents = value * 100
    if cents != cents.to_integral_value():
        raise AmountError(f"more than 2 decimals in {value}")
    return int(cents)
