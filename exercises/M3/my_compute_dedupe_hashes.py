"""Your version of compute_dedupe_hashes. See README.md for what it must do."""

import uuid
from collections.abc import Sequence

from app.services.dedupe import DedupeInput  # the row shape; write the logic yourself


def compute_dedupe_hashes(rows: Sequence[DedupeInput], account_id: uuid.UUID) -> list[str]:
    raise NotImplementedError("Write me! See exercises/M3/README.md")
