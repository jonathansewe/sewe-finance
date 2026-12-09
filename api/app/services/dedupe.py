"""Give every imported row a fingerprint so a statement is never imported twice.

Rule A (OFX/QFX with a FITID): hash the bank's own transaction id.
Rule B (CSV, or OFX rows without one): hash date + cents + normalized
description + occurrence_index, where occurrence_index numbers identical
rows 1, 2, 3 in file order. That keeps two real $2.90 subway rides on one
day as two rows, while an overlapping statement produces the same hashes
again and is skipped (SPEC 5.1, D-01). `compute_dedupe_hashes` is the M3
rewrite exercise.
"""

import hashlib
import re
import unicodedata
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

_SPACES = re.compile(r"\s+")


def normalize_v1(description: str) -> str:
    """FROZEN. Changing this changes every hash; ship normalize_v2 instead."""
    text = unicodedata.normalize("NFKC", description).casefold()
    return _SPACES.sub(" ", text).strip()


@dataclass(frozen=True)
class DedupeInput:
    posted_on: date
    amount_cents: int
    description: str
    fitid: str | None = None


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def compute_dedupe_hashes(rows: Sequence[DedupeInput], account_id: uuid.UUID) -> list[str]:
    """One hash per row, in the same order as `rows`."""
    seen: dict[tuple[date, int, str], int] = {}
    hashes: list[str] = []
    for row in rows:
        if row.fitid:
            hashes.append(_sha256(f"fitid|{account_id}|{row.fitid}"))
            continue
        normalized = normalize_v1(row.description)
        key = (row.posted_on, row.amount_cents, normalized)
        seen[key] = seen.get(key, 0) + 1
        hashes.append(
            _sha256(
                f"row|{account_id}|{row.posted_on.isoformat()}|{row.amount_cents}"
                f"|{normalized}|{seen[key]}"
            )
        )
    return hashes
