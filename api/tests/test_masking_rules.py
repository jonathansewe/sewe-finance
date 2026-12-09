"""Name masking (D-09, D-27) and RE2 rule validation and matching (D-08)."""

import time

import pytest

from app.errors import ApiError
from app.services.masking import mask_people
from app.services.merchant import merchant_key
from app.services.rules import keyword_matches, rule_matches, validate_pattern

PEOPLE = ["JANE DOE", "Jane Doe", "JOHN SMITH", "JANEDOE", "J DOE"]


@pytest.mark.parametrize(
    ("text", "masked"),
    [
        ("Zelle payment to JANE DOE 12345", "Zelle payment to [PERSON]"),
        ("ZELLE FROM JOHN SMITH", "ZELLE FROM [PERSON]"),
        ("VENMO *JOHN SMITH", "VENMO *[PERSON]"),
        ("VENMO PAYMENT TO JANE DOE", "VENMO PAYMENT TO [PERSON]"),
        ("Cash App*Jane Doe", "Cash App*[PERSON]"),
        ("PAYPAL *JANEDOE", "PAYPAL *[PERSON]"),
        ("APPLE CASH SENT MONEY TO JANE DOE", "APPLE CASH SENT MONEY TO [PERSON]"),
        ("TRANSFER TO J DOE", "TRANSFER TO [PERSON]"),
        ("ONLINE TRANSFER FROM JOHN SMITH REF 99", "ONLINE TRANSFER FROM [PERSON]"),
    ],
)
def test_people_are_masked(text: str, masked: str) -> None:
    assert mask_people(text) == masked
    assert not any(name.casefold() in mask_people(text).casefold() for name in PEOPLE)


@pytest.mark.parametrize(
    "text",
    [
        "PAYPAL *NETFLIX",
        "PAYPAL *SPOTIFY P1234",
        "TRANSFER TO SAVINGS ...1234",
        "TRANSFER FROM CHECKING ••••5678",
        "KEY FOOD #212",
        "MTA*NYCT PAYGO",
    ],
)
def test_merchants_and_own_accounts_are_kept(text: str) -> None:
    assert mask_people(text) == text


def test_rule_length_limit() -> None:
    assert validate_pattern("contains", "x" * 200) == "x" * 200
    with pytest.raises(ApiError) as err:
        validate_pattern("contains", "x" * 201)
    assert err.value.code == "rule_pattern_too_long"


@pytest.mark.parametrize("pattern", [r"(?=key)food", r"(a)\1", r"(?<!x)food"])
def test_lookaround_and_backreferences_are_unsupported(pattern: str) -> None:
    with pytest.raises(ApiError) as err:
        validate_pattern("regex", pattern)
    assert err.value.code == "rule_pattern_unsupported"


@pytest.mark.parametrize("pattern", ["(unclosed", "[a-", "*star", "   "])
def test_invalid_patterns(pattern: str) -> None:
    with pytest.raises(ApiError) as err:
        validate_pattern("regex", pattern)
    assert err.value.code == "rule_pattern_invalid"


def test_catastrophic_pattern_runs_in_linear_time() -> None:
    # (a+)+$ against "aaaa…b" takes exponential time in Python's re. RE2: instant.
    pattern = validate_pattern("regex", "(a+)+$")
    started = time.perf_counter()
    assert not rule_matches("regex", pattern, "a" * 5000 + "b")
    assert time.perf_counter() - started < 0.5


def test_matching_ignores_case_and_spacing() -> None:
    assert rule_matches("exact", "key food #212", "KEY  FOOD #212 ")
    assert rule_matches("contains", "jane doe", "Zelle payment to JANE DOE 12345")
    assert rule_matches("regex", r"^mta\*", "MTA*NYCT PAYGO")
    assert not rule_matches("exact", "key food", "KEY FOOD #212")


def test_keywords_match_whole_words_only() -> None:
    assert keyword_matches("mta", "MTA*NYCT PAYGO")
    assert not keyword_matches("mta", "MONTANA STEAKHOUSE")
    assert keyword_matches("uber eats", "UBER EATS PENDING")
    assert not keyword_matches("rent", "CURRENT ACCOUNT FEE")


@pytest.mark.parametrize(
    ("description", "key"),
    [
        ("KEY FOOD #212", "key food"),
        ("Zelle payment to JANE DOE 12345", "zelle payment to jane doe"),
        ("MTA*NYCT PAYGO", "mta*nyct paygo"),
        ("AMAZON MKTPL*2K4AB1C22", "amazon"),
        ("CVS/PHARMACY #10432", "cvs/pharmacy"),
    ],
)
def test_merchant_key(description: str, key: str) -> None:
    assert merchant_key(description) == key
