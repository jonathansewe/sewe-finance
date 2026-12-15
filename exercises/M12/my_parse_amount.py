"""Your version of parse_amount_cents. See README.md for the rules."""

from app.services.currency import exponent  # noqa: F401  (you'll need these)
from app.services.money import AmountError  # noqa: F401


def parse_amount_cents(text: str, currency: str = "USD") -> int:
    raise NotImplementedError("Write me! See exercises/M12/README.md")
