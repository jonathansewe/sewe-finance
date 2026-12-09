"""Tests for the M6 exercise. By default they run against YOUR file
(my_match_receipt.py). CI sets SOLUTION=reference to run the same tests
against api/app/services/receipts.py, which proves the tests are right.
"""

import os
import sys
import uuid
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "api"))

from app.services.receipts import Candidate  # noqa: E402

if os.environ.get("SOLUTION") == "reference":
    from app.services.receipts import match_receipt_to_transaction
else:
    from my_match_receipt import match_receipt_to_transaction  # type: ignore[no-redef]

DAY = date(2026, 10, 10)


def cand(day: int, cents: int = -4218, id_: int = 1) -> Candidate:
    return Candidate(uuid.UUID(int=id_), date(2026, 10, day), cents)


def test_exact_amount_same_day() -> None:
    assert match_receipt_to_transaction(4218, DAY, [cand(10)]) == uuid.UUID(int=1)


def test_no_candidates_is_none() -> None:
    assert match_receipt_to_transaction(4218, DAY, []) is None


def test_amount_must_be_exact() -> None:
    assert match_receipt_to_transaction(4218, DAY, [cand(10, -4217), cand(10, -4219)]) is None


def test_a_refund_never_matches() -> None:
    assert match_receipt_to_transaction(4218, DAY, [cand(10, +4218)]) is None


def test_three_days_is_in_four_is_out_on_both_sides() -> None:
    assert match_receipt_to_transaction(4218, DAY, [cand(7)]) == uuid.UUID(int=1)
    assert match_receipt_to_transaction(4218, DAY, [cand(13)]) == uuid.UUID(int=1)
    assert match_receipt_to_transaction(4218, DAY, [cand(6)]) is None
    assert match_receipt_to_transaction(4218, DAY, [cand(14)]) is None


def test_closest_date_wins() -> None:
    far, near = cand(8, id_=1), cand(11, id_=2)
    assert match_receipt_to_transaction(4218, DAY, [far, near]) == near.id


def test_tie_goes_to_the_earlier_date() -> None:
    before, after = cand(9, id_=2), cand(11, id_=1)
    assert match_receipt_to_transaction(4218, DAY, [after, before]) == before.id


def test_full_tie_goes_to_the_smaller_id_whatever_the_order() -> None:
    a, b = cand(10, id_=5), cand(10, id_=3)
    assert match_receipt_to_transaction(4218, DAY, [a, b]) == b.id
    assert match_receipt_to_transaction(4218, DAY, [b, a]) == b.id


def test_other_amounts_are_ignored_even_when_closer_in_date() -> None:
    right, wrong = cand(8, -4218, id_=1), cand(10, -999, id_=2)
    assert match_receipt_to_transaction(4218, DAY, [wrong, right]) == right.id
