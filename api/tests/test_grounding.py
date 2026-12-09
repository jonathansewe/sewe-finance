"""The grounding check: which money figures count, and which are ungrounded."""

import pytest

from app.services.grounding import find_ungrounded_amounts, money_figures

RESULTS = [
    {
        "spent": {"amount_cents": 13011, "display": "$130.11"},
        "items": [{"spent": {"amount_cents": 4218, "display": "$42.18"}}],
        "net": {"amount_cents": -1200, "display": "-$12.00"},
        "transaction_count": 11,
    }
]


@pytest.mark.parametrize(
    ("text", "cents"),
    [
        ("$12", 1200),
        ("$1,234.56", 123456),
        ("-$1,234.56", 123456),
        ("US$5.5", 550),
        ("USD 7", 700),
        ("12.50 USD", 1250),
        ("1 234,56 $", 123456),
        ("1 234,56 $US", 123456),
        ("12,34 $", 1234),
        ("1.234,56 $", 123456),
        ("12 dollars", 1200),
        ("3 dólares", 300),
        ("$1,234", 123400),  # three digits after a comma: a thousands mark
    ],
)
def test_figures_are_read_in_every_format(text: str, cents: int) -> None:
    assert [c for _, c in money_figures(f"You paid {text} today.")] == [cents]


def test_numbers_that_are_not_money_are_ignored() -> None:
    text = "In 2026, 30% of your 11 transactions on 2026-10-14 were at store 212."
    assert money_figures(text) == []


def test_grounded_answer_has_no_findings() -> None:
    answer = "You spent $130.11 in total, $42.18 of it at Key Food. Net: -$12.00."
    assert find_ungrounded_amounts(answer, RESULTS) == []


def test_sign_and_format_do_not_matter() -> None:
    assert find_ungrounded_amounts("Net was $12.00, or 12,00 $.", RESULTS) == []


def test_invented_rounded_or_summed_figures_are_caught() -> None:
    answer = "About $130 in total, and $172.29 with the groceries added up. $42.18 is right."
    assert find_ungrounded_amounts(answer, RESULTS) == ["$130", "$172.29"]


def test_each_bad_figure_is_listed_once_in_order() -> None:
    assert find_ungrounded_amounts("$99.00, then $98.00, then $99.00 again", RESULTS) == [
        "$99.00",
        "$98.00",
    ]


def test_no_tool_results_means_every_figure_is_ungrounded() -> None:
    assert find_ungrounded_amounts("You spent $5.", []) == ["$5"]
    assert find_ungrounded_amounts("No figures here.", []) == []


def test_counts_are_not_amounts() -> None:
    # 11 transactions is a count, not cents; only *_cents and display values are amounts.
    assert find_ungrounded_amounts("That is $11.00.", RESULTS) == ["$11.00"]
