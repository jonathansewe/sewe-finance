"""Your version of detect_subscriptions. See README.md for what it must do."""

from collections.abc import Sequence

from app.services.reports import SubInput, Subscription  # the shapes; write the logic yourself


def detect_subscriptions(transactions: Sequence[SubInput]) -> list[Subscription]:
    raise NotImplementedError("Write me! See exercises/M5/README.md")
