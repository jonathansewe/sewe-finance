"""Your version of match_receipt_to_transaction. See README.md for what it must do."""

import uuid
from collections.abc import Sequence
from datetime import date

from app.services.receipts import Candidate  # the shape; write the logic yourself


def match_receipt_to_transaction(
    total_cents: int, purchased_on: date, candidates: Sequence[Candidate]
) -> uuid.UUID | None:
    raise NotImplementedError("Write me! See exercises/M6/README.md")
