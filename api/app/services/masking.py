"""Replace people's names with [PERSON] before any text goes to the AI.

Transfer lines like "Zelle payment to JANE DOE" carry the names of third
parties who never agreed to share data with an AI provider (D-09, D-27).
Only the text sent to the AI is masked; the database keeps the original,
so the user's own rules ("JANE DOE" → Mom) still work, and they run first.
Merchants after "PAYPAL *" are kept when they're on a known-merchant list.
"""

import re

PERSON = "[PERSON]"

# Merchants that bill through PayPal: their names are useful, not private.
_PAYPAL_MERCHANTS = (
    "netflix", "spotify", "uber", "ebay", "steam", "microsoft", "google", "apple",
    "hulu", "adobe", "airbnb", "doordash", "etsy", "walmart", "target", "disney",
)  # fmt: skip

# What follows "TRANSFER TO/FROM" when it's one of your own accounts, not a person.
_ACCOUNT_REF = re.compile(
    r"^(checking|savings|saving|credit|card|acct|account|chk|sav|loan|brokerage"
    r"|x+\d|\*+\d|\.{2,}\s*\d|••••|\d)",
    re.IGNORECASE,
)

_RULES: list[tuple[re.Pattern[str], str]] = [
    # Zelle payment to JANE DOE 12345 → Zelle payment to [PERSON]
    (re.compile(r"\b(zelle(?:\s+(?:payment|transfer|pmt))?\s+(?:to|from)\s+).+$", re.I), "zelle"),
    # VENMO *JOHN SMITH / Cash App*Jane Doe
    (re.compile(r"\b(venmo\s*\*\s*).+$", re.I), "plain"),
    (re.compile(r"\b(venmo\s+(?:payment|cashout)?\s*(?:to|from)\s+).+$", re.I), "plain"),
    (re.compile(r"\b(cash\s*app\s*\*\s*).+$", re.I), "plain"),
    (re.compile(r"\b(cash\s*app\s+(?:payment\s+)?(?:to|from)\s+).+$", re.I), "plain"),
    # APPLE CASH SENT MONEY TO JANE DOE
    (
        re.compile(
            r"\b(apple\s+cash\s+(?:sent\s+money\s+to|received\s+from|payment\s+(?:to|from))\s+).+$",
            re.I,
        ),
        "plain",
    ),  # noqa: E501
    # PAYPAL *JANEDOE (but not PAYPAL *NETFLIX)
    (re.compile(r"\b(paypal\s*\*\s*)(.+)$", re.I), "paypal"),
    # TRANSFER TO J DOE (but not TRANSFER TO SAVINGS ...1234)
    (re.compile(r"\b(transfer\s+(?:to|from)\s+)(.+)$", re.I), "transfer"),
]


def mask_people(description: str) -> str:
    text = description
    for pattern, kind in _RULES:
        match = pattern.search(text)
        if not match:
            continue
        rest = text[match.end(1) :].strip()
        if kind == "paypal" and rest.casefold().startswith(_PAYPAL_MERCHANTS):
            continue
        if kind == "transfer" and _ACCOUNT_REF.match(rest):
            continue
        text = text[: match.end(1)] + PERSON
    return text
