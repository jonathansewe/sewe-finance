"""Dedupe hashes (SPEC 5.1, D-01): twins stay twins, re-imports match."""

import uuid
from datetime import date

from app.services.dedupe import DedupeInput, compute_dedupe_hashes, normalize_v1

ACCOUNT = uuid.UUID("11111111-1111-1111-1111-111111111111")
OMNY = DedupeInput(date(2026, 10, 3), -290, "MTA*NYCT PAYGO")


def test_normalize_v1_is_stable() -> None:
    assert normalize_v1("  MTA*NYCT\tPAYGO ") == "mta*nyct paygo"
    assert normalize_v1("ＫＥＹ　ＦＯＯＤ") == "key food"  # full-width → NFKC
    assert normalize_v1("Café") == normalize_v1("CAFÉ")


def test_two_identical_rides_same_day_get_different_hashes() -> None:
    first, second = compute_dedupe_hashes([OMNY, OMNY], ACCOUNT)
    assert first != second


def test_same_file_twice_gives_identical_hashes() -> None:
    rows = [OMNY, OMNY, DedupeInput(date(2026, 10, 5), 124000, "PAYROLL")]
    assert compute_dedupe_hashes(rows, ACCOUNT) == compute_dedupe_hashes(rows, ACCOUNT)


def test_overlap_matches_and_extra_twin_is_new() -> None:
    a = compute_dedupe_hashes([OMNY, OMNY], ACCOUNT)
    b = compute_dedupe_hashes([OMNY, OMNY, OMNY], ACCOUNT)  # the later export saw a 3rd ride
    assert b[:2] == a and b[2] not in a


def test_case_and_spacing_dont_create_duplicates() -> None:
    a = compute_dedupe_hashes([OMNY], ACCOUNT)
    b = compute_dedupe_hashes([DedupeInput(date(2026, 10, 3), -290, "mta*nyct  paygo")], ACCOUNT)
    assert a == b


def test_fitid_rule_wins_and_ignores_text() -> None:
    a = DedupeInput(date(2026, 10, 3), -290, "MTA", fitid="X1")
    b = DedupeInput(date(2026, 10, 4), -999, "different text", fitid="X1")
    assert compute_dedupe_hashes([a], ACCOUNT) == compute_dedupe_hashes([b], ACCOUNT)


def test_fitid_rows_dont_count_as_occurrences() -> None:
    with_fitid = DedupeInput(OMNY.posted_on, OMNY.amount_cents, OMNY.description, fitid="F")
    assert (
        compute_dedupe_hashes([with_fitid, OMNY], ACCOUNT)[1]
        == compute_dedupe_hashes([OMNY], ACCOUNT)[0]
    )


def test_hashes_are_scoped_to_the_account() -> None:
    other = uuid.UUID("22222222-2222-2222-2222-222222222222")
    assert compute_dedupe_hashes([OMNY], ACCOUNT) != compute_dedupe_hashes([OMNY], other)
