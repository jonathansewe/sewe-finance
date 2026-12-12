"""Tests for the M7 exercise. By default they run against YOUR file
(my_find_ungrounded_amounts.py). CI sets SOLUTION=reference to run the same
tests against api/app/services/grounding.py, which proves the tests are right.
"""

import os
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "api"))

if os.environ.get("SOLUTION") == "reference":
    from app.services.grounding import find_ungrounded_amounts
else:
    from my_find_ungrounded_amounts import find_ungrounded_amounts  # type: ignore[no-redef]

RESULTS = [
    {
        "spent": {"amount_cents": 13011, "display": "$130.11"},
        "categories": [{"name": "Groceries", "spent": {"amount_cents": 4218, "display": "$42.18"}}],
        "net": {"amount_cents": -1200, "display": "-$12.00"},
        "transaction_count": 11,
    },
    {"points": [{"income": {"amount_cents": 124000, "display": "$1,240.00"}}]},
]


def test_a_grounded_answer_has_no_findings() -> None:
    answer = "You spent $130.11, $42.18 of it on groceries, and earned $1,240.00."
    assert find_ungrounded_amounts(answer, RESULTS) == []


def test_text_without_money_has_no_findings() -> None:
    text = "In 2026, 30% of your 11 transactions were small."
    assert find_ungrounded_amounts(text, RESULTS) == []
    assert find_ungrounded_amounts("", RESULTS) == []


def test_an_invented_figure_is_returned_as_written() -> None:
    assert find_ungrounded_amounts("You spent $131.00.", RESULTS) == ["$131.00"]


def test_rounded_and_summed_figures_are_ungrounded() -> None:
    answer = "About $130 in total; $172.29 if you add groceries; $42.18 is exact."
    assert find_ungrounded_amounts(answer, RESULTS) == ["$130", "$172.29"]


def test_sign_does_not_matter() -> None:
    assert find_ungrounded_amounts("Your net was $12.00, or -$12.00 as a number.", RESULTS) == []


@pytest.mark.parametrize(
    "written",
    ["130,11 $", "130,11 $US", "USD 130.11", "130.11 USD", "US$130.11", "1.240,00 $", "1 240,00 $"],
)
def test_other_ways_of_writing_a_grounded_amount(written: str) -> None:
    assert find_ungrounded_amounts(f"Total: {written}", RESULTS) == []


@pytest.mark.parametrize(
    ("written", "grounded"),
    [
        ("$1,240", True),  # three digits after the mark: thousands, so 1,240 dollars = 124000 cents
        ("1.240 dollars", True),
        ("$12,40", False),  # two digits after the mark: decimals, so 12.40 dollars
        ("$1,24", False),
    ],
)
def test_thousands_marks_are_not_decimals(written: str, grounded: bool) -> None:
    found = find_ungrounded_amounts(f"It was {written}.", RESULTS)
    assert (found == []) is grounded


def test_each_bad_figure_once_in_order_of_appearance() -> None:
    assert find_ungrounded_amounts("$99.00, then $98.00, then $99.00 again", RESULTS) == [
        "$99.00",
        "$98.00",
    ]


def test_counts_are_not_amounts() -> None:
    # transaction_count 11 is not cents, so "$11.00" is not grounded by it.
    assert find_ungrounded_amounts("That was $11.00.", RESULTS) == ["$11.00"]


def test_no_results_means_every_figure_is_ungrounded() -> None:
    assert find_ungrounded_amounts("You spent $5.", []) == ["$5"]
