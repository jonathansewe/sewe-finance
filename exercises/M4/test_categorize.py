"""Tests for the M4 exercise. By default they run against YOUR file
(my_categorize.py). CI sets SOLUTION=reference to run the same tests
against api/app/services/categorizer.py, which proves the tests are right.
"""

import os
import sys
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "api"))

from app.services.categorizer import RuleSpec  # noqa: E402

if os.environ.get("SOLUTION") == "reference":
    from app.services.categorizer import categorize
else:
    from my_categorize import categorize  # type: ignore[no-redef]

FOOD, TRANSPORT, MOM, TRAVEL = (uuid.uuid4() for _ in range(4))
BUILTINS = [("uber eats", FOOD), ("mta", TRANSPORT), ("uber", TRANSPORT)]


def test_nothing_matches() -> None:
    assert categorize("SOMETHING NEW", [], BUILTINS) is None


def test_builtin_keyword_whole_words() -> None:
    assert categorize("MTA*NYCT PAYGO", [], BUILTINS) == TRANSPORT
    assert categorize("MONTANA STEAKHOUSE", [], BUILTINS) is None
    assert categorize("UBER EATS PENDING", [], BUILTINS) == FOOD  # first keyword wins


def test_user_rules_beat_builtins() -> None:
    rules = [RuleSpec("contains", "nyct", TRAVEL)]
    assert categorize("MTA*NYCT PAYGO", rules, BUILTINS) == TRAVEL


def test_exact_then_contains_then_regex() -> None:
    rules = [
        RuleSpec("regex", "jane", TRAVEL),
        RuleSpec("contains", "jane doe", FOOD),
        RuleSpec("exact", "zelle payment to jane doe", MOM),
    ]
    assert categorize("Zelle payment to JANE DOE", rules, BUILTINS) == MOM
    assert categorize("Zelle payment to JANE DOE 123", rules, BUILTINS) == FOOD
    assert categorize("Venmo JANE", rules, BUILTINS) == TRAVEL


def test_order_is_kept_within_a_type() -> None:
    rules = [RuleSpec("contains", "key food", FOOD), RuleSpec("contains", "key", MOM)]
    assert categorize("KEY FOOD #212", rules, []) == FOOD


def test_case_and_spacing_dont_matter() -> None:
    assert categorize("  key   FOOD ", [RuleSpec("exact", "Key Food", FOOD)], []) == FOOD


def test_regex_is_case_insensitive_and_never_hangs() -> None:
    assert categorize("MTA*NYCT", [RuleSpec("regex", r"^mta\*", TRAVEL)], []) == TRAVEL
    assert categorize("a" * 5000 + "b", [RuleSpec("regex", "(a+)+$", MOM)], []) is None
