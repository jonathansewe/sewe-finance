"""Helpers for M3 tests: a signed-in user with two-factor on, and uploads."""

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from httpx2 import Response

from tests.conftest import Outbox, bearer, enable_totp, signup_and_verify

FIXTURES = Path(__file__).parent / "fixtures"


def bank_user(client: TestClient, outbox: Outbox, email: str = "jo@example.com") -> dict[str, str]:
    """Headers for a verified user with TOTP on (bank routes require it)."""
    token = signup_and_verify(client, outbox, email)["access_token"]
    enable_totp(client, token)
    return bearer(token)


def new_account(
    client: TestClient, headers: dict[str, str], nickname: str = "Checking", **extra: Any
) -> str:
    r = client.post(
        "/api/v1/accounts",
        headers=headers,
        json={"nickname": nickname, "type": "checking", **extra},
    )
    assert r.status_code == 201, r.text
    account_id: str = r.json()["id"]
    return account_id


def upload(
    client: TestClient,
    headers: dict[str, str],
    account_id: str,
    name: str,
    data: bytes | None = None,
    mapping: str | None = None,
) -> Response:
    content = data if data is not None else (FIXTURES / name).read_bytes()
    fields = {"account_id": account_id}
    if mapping is not None:
        fields["mapping"] = mapping
    return client.post(
        "/api/v1/imports/preview",
        headers=headers,
        files={"file": (name, content, "application/octet-stream")},
        data=fields,
    )


def import_file(
    client: TestClient,
    headers: dict[str, str],
    account_id: str,
    name: str,
    data: bytes | None = None,
) -> dict[str, Any]:
    """Preview then confirm; returns the confirm response."""
    r = upload(client, headers, account_id, name, data)
    assert r.status_code == 200 and r.json()["status"] == "ready", r.text
    r = client.post(f"/api/v1/imports/{r.json()['import_id']}/confirm", headers=headers)
    assert r.status_code == 200, r.text
    body: dict[str, Any] = r.json()
    return body


def all_transactions(
    client: TestClient, headers: dict[str, str], **params: str
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    page = 1
    while True:
        r = client.get(
            "/api/v1/transactions", headers=headers, params={**params, "page": str(page)}
        )
        assert r.status_code == 200, r.text
        items += r.json()["items"]
        if not r.json()["has_more"]:
            return items
        page += 1
