"""Tests for the M9 exercise. By default they run against YOUR file
(my_validate_production_settings.py). CI sets SOLUTION=reference to run the
same tests against api/app/config.py, which proves the tests are right.
"""

import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "api"))

from app.config import DEV_DATA_ENCRYPTION_KEY, DEV_JWT_SECRET  # noqa: E402

if os.environ.get("SOLUTION") == "reference":
    from app.config import validate_production_settings
else:
    from my_validate_production_settings import validate_production_settings  # type: ignore[no-redef]


def good(**over: object) -> SimpleNamespace:
    base = {
        "jwt_secret": "x" * 40,
        "data_encryption_key": "B" * 43 + "=",
        "forwarded_allow_ips": "10.0.0.0/8",
        "email_provider": "resend",
        "resend_api_key": "re_123",
        "cookie_secure": True,
    }
    return SimpleNamespace(**{**base, **over})


def test_safe_settings_have_no_problems() -> None:
    assert validate_production_settings(good()) == []


def test_dev_jwt_secret_is_a_problem() -> None:
    (problem,) = validate_production_settings(good(jwt_secret=DEV_JWT_SECRET))
    assert "JWT_SECRET" in problem


def test_short_jwt_secret_is_a_problem() -> None:
    (problem,) = validate_production_settings(good(jwt_secret="y" * 31))
    assert "JWT_SECRET" in problem
    assert validate_production_settings(good(jwt_secret="y" * 32)) == []


def test_dev_encryption_key_is_a_problem() -> None:
    (problem,) = validate_production_settings(good(data_encryption_key=DEV_DATA_ENCRYPTION_KEY))
    assert "DATA_ENCRYPTION_KEY" in problem


@pytest.mark.parametrize("value", ["127.0.0.1", "::1", "127.0.0.1, ::1", "", " , ", "127.0.0.1,,"])
def test_loopback_only_proxies_are_a_problem(value: str) -> None:
    (problem,) = validate_production_settings(good(forwarded_allow_ips=value))
    assert "FORWARDED_ALLOW_IPS" in problem


@pytest.mark.parametrize("value", ["*", "10.0.0.0/8, *", "127.0.0.1,*"])
def test_star_is_one_problem(value: str) -> None:
    problems = validate_production_settings(good(forwarded_allow_ips=value))
    assert len(problems) == 1 and "FORWARDED_ALLOW_IPS" in problems[0]


def test_real_proxy_ranges_are_fine() -> None:
    assert validate_production_settings(good(forwarded_allow_ips="10.0.0.0/8, 172.16.0.0/12")) == []


@pytest.mark.parametrize(
    "over",
    [
        {"email_provider": "console"},
        {"resend_api_key": ""},
        {"email_provider": "console", "resend_api_key": ""},
    ],
)
def test_email_must_be_resend_with_a_key(over: dict[str, str]) -> None:
    (problem,) = validate_production_settings(good(**over))
    assert "RESEND_API_KEY" in problem


def test_cookie_must_be_secure() -> None:
    (problem,) = validate_production_settings(good(cookie_secure=False))
    assert "COOKIE_SECURE" in problem


def test_every_problem_is_reported_at_once() -> None:
    problems = validate_production_settings(
        SimpleNamespace(
            jwt_secret=DEV_JWT_SECRET,
            data_encryption_key=DEV_DATA_ENCRYPTION_KEY,
            forwarded_allow_ips="127.0.0.1",
            email_provider="console",
            resend_api_key="",
            cookie_secure=False,
        )
    )
    assert len(problems) == 5


def test_settings_object_is_not_changed() -> None:
    s = good(forwarded_allow_ips=" 127.0.0.1 , ")
    validate_production_settings(s)
    assert s.forwarded_allow_ips == " 127.0.0.1 , "
