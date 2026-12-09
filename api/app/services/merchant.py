"""Turn a description into a "merchant key" for 'Apply to all from this merchant?'.

Store numbers, reference ids and dates change from one purchase to the next
("KEY FOOD #212", "KEY FOOD #48"); the merchant doesn't. So the key is the
normalized description with every token that holds a digit removed, cut to
the first 5 words: "KEY FOOD #212" → "key food", "Zelle payment to JANE DOE
12345" → "zelle payment to jane doe".
"""

from app.services.dedupe import normalize_v1

MAX_WORDS = 5


def merchant_key(description: str) -> str:
    words = [
        w for w in normalize_v1(description).split(" ") if w and not any(c.isdigit() for c in w)
    ]
    words = [w for w in words if any(c.isalpha() for c in w)]
    return " ".join(words[:MAX_WORDS])
