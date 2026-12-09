"""Category rules: validate them when saved, match them against descriptions.

Regex rules run on RE2 (`google-re2`), never Python's `re`: RE2 guarantees
linear-time matching, so no pattern can freeze the server (no ReDoS). The
price is no backreferences or lookaround, which no merchant name needs
(D-08). Exact and contains rules compare normalized text, so case and
spacing never matter.
"""

import re
from functools import lru_cache

import re2  # type: ignore[import-untyped]

from app.errors import ApiError
from app.services.dedupe import normalize_v1

MAX_PATTERN = 200


def _options() -> "re2.Options":
    options = re2.Options()
    options.case_sensitive = False
    options.log_errors = False  # we report the error ourselves
    options.max_mem = 1 << 20  # 1 MB per compiled pattern
    return options


@lru_cache(maxsize=1024)
def compile_rule(pattern: str) -> "re2._Regexp":
    return re2.compile(pattern, _options())


def validate_pattern(match_type: str, pattern: str) -> str:
    """Return the pattern to store, or raise a 422 the app can translate."""
    cleaned = pattern.strip()
    if not cleaned:
        raise ApiError(422, "rule_pattern_invalid", "The pattern is empty")
    if len(cleaned) > MAX_PATTERN:
        raise ApiError(
            422, "rule_pattern_too_long", f"Patterns are limited to {MAX_PATTERN} characters"
        )
    if match_type != "regex":
        return cleaned
    try:
        compile_rule(cleaned)
    except re2.error:
        # Valid for Python but not RE2 → a feature RE2 leaves out on purpose.
        try:
            re.compile(cleaned)
        except re.error:
            raise ApiError(
                422, "rule_pattern_invalid", "This pattern isn't a valid regex"
            ) from None
        raise ApiError(
            422,
            "rule_pattern_unsupported",
            "Backreferences and lookaround (?=, ?!, ?<=, \\1) aren't supported",
        ) from None
    return cleaned


def rule_matches(match_type: str, pattern: str, description: str) -> bool:
    if match_type == "exact":
        return normalize_v1(description) == normalize_v1(pattern)
    if match_type == "contains":
        return normalize_v1(pattern) in normalize_v1(description)
    return compile_rule(pattern).search(description) is not None


@lru_cache(maxsize=256)
def _keyword(word: str) -> re.Pattern[str]:
    # Whole words only: "mta" matches "mta*nyct" but not "montana".
    return re.compile(rf"(?<![a-z0-9]){re.escape(word)}(?![a-z0-9])")


def keyword_matches(keyword: str, description: str) -> bool:
    return _keyword(keyword).search(normalize_v1(description)) is not None
