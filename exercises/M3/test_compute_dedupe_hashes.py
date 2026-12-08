"""Tests for the M3 exercise. By default they run against YOUR file
(my_compute_dedupe_hashes.py). CI sets SOLUTION=reference to run the same
tests against api/app/services/dedupe.py, which proves the tests are right.
"""

import hashlib
import os
import sys
import uuid
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "api"))

from app.services.dedupe import DedupeInput  # noqa: E402

if os.environ.get("SOLUTION") == "reference":
    from app.services.dedupe import compute_dedupe_hashes
else:
    from my_compute_dedupe_hashes import compute_dedupe_hashes  # type: ignore[no-redef]

ACCOUNT = uuid.UUID("11111111-1111-1111-1111-111111111111")
RIDE = DedupeInput(date(2026, 10, 3), -290, "MTA*NYCT PAYGO")


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def test_exact_format_of_rule_b() -> None:
    expected = sha(f"row|{ACCOUNT}|2026-10-03|-290|mta*nyct paygo|1")
    assert compute_dedupe_hashes([RIDE], ACCOUNT) == [expected]


def test_exact_format_of_rule_a() -> None:
    row = DedupeInput(date(2026, 10, 3), -290, "MTA", fitid="202610030001")
    assert compute_dedupe_hashes([row], ACCOUNT) == [sha(f"fitid|{ACCOUNT}|202610030001")]


def test_twin_rides_on_one_day_are_two_rows() -> None:
    first, second = compute_dedupe_hashes([RIDE, RIDE], ACCOUNT)
    assert first != second
    assert second == sha(f"row|{ACCOUNT}|2026-10-03|-290|mta*nyct paygo|2")


def test_same_file_twice_gives_the_same_hashes() -> None:
    rows = [RIDE, RIDE, DedupeInput(date(2026, 10, 5), 124000, "PAYROLL")]
    assert compute_dedupe_hashes(rows, ACCOUNT) == compute_dedupe_hashes(list(rows), ACCOUNT)


def test_overlap_and_a_later_extra_ride() -> None:
    early = compute_dedupe_hashes([RIDE, RIDE], ACCOUNT)
    later = compute_dedupe_hashes([RIDE, RIDE, RIDE], ACCOUNT)
    assert later[:2] == early and later[2] not in early


def test_normalization() -> None:
    messy = DedupeInput(date(2026, 10, 3), -290, "  mta*NYCT\t PAYGO ")
    assert compute_dedupe_hashes([messy], ACCOUNT) == compute_dedupe_hashes([RIDE], ACCOUNT)
    wide = DedupeInput(date(2026, 10, 3), -290, "ＭＴＡ*NYCT PAYGO")  # full-width letters
    assert compute_dedupe_hashes([wide], ACCOUNT) == compute_dedupe_hashes([RIDE], ACCOUNT)


def test_different_amount_or_day_is_a_different_row() -> None:
    other_day = DedupeInput(date(2026, 10, 4), -290, RIDE.description)
    other_cents = DedupeInput(RIDE.posted_on, -291, RIDE.description)
    hashes = compute_dedupe_hashes([RIDE, other_day, other_cents], ACCOUNT)
    assert len(set(hashes)) == 3
    assert hashes[1] == sha(f"row|{ACCOUNT}|2026-10-04|-290|mta*nyct paygo|1")


def test_fitid_rows_do_not_count_as_occurrences() -> None:
    with_fitid = DedupeInput(RIDE.posted_on, RIDE.amount_cents, RIDE.description, fitid="F1")
    assert compute_dedupe_hashes([with_fitid, RIDE], ACCOUNT)[1] == sha(
        f"row|{ACCOUNT}|2026-10-03|-290|mta*nyct paygo|1"
    )


def test_account_is_part_of_the_hash() -> None:
    other = uuid.UUID("22222222-2222-2222-2222-222222222222")
    assert compute_dedupe_hashes([RIDE], ACCOUNT) != compute_dedupe_hashes([RIDE], other)
