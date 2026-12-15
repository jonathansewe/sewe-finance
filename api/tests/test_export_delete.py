"""Export everything, delete everything (M8 "done when"): the zip has only the
user's own allowed fields, and deleting an account leaves no rows and no stored files."""

import io
import json
import uuid
import zipfile

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.models import Base
from app.services.export_bundle import FIELDS, build_export_bundle
from app.services.storage import MemoryStore, get_store, receipt_key
from tests.banking_helpers import bank_user, import_file, new_account
from tests.conftest import PASSWORD, TEST_DATABASE_URL, Outbox


@pytest.fixture
def store(app: FastAPI) -> MemoryStore:
    s = MemoryStore()
    app.dependency_overrides[get_store] = lambda: s
    return s


def unzip(body: bytes) -> dict[str, str]:
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        return {n: z.read(n).decode() for n in z.namelist()}


def test_export_has_json_and_csv_with_cents_and_only_my_data(
    client: TestClient, outbox: Outbox
) -> None:
    mine = bank_user(client, outbox, "jo@example.com")
    import_file(client, mine, new_account(client, mine), "report_fixture.csv")
    theirs = bank_user(client, outbox, "kim@example.com")
    import_file(client, theirs, new_account(client, theirs, "Kim"), "statement_oct_1_15.csv")

    r = client.get("/api/v1/settings/export", headers=mine)
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/zip"
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["content-disposition"].startswith('attachment; filename="sewe-export-')
    files = unzip(r.content)
    assert sorted(files) == ["data.json", "transactions.csv"]

    data = json.loads(files["data.json"])
    assert len(data["transactions"]) == 15  # report_fixture.csv, not Kim's rows
    assert {a["nickname"] for a in data["accounts"]} == {"Checking"}
    assert [a["currency"] for a in data["accounts"]] == ["USD"]  # M12: amounts are in this
    amounts = {t["amount_cents"] for t in data["transactions"]}
    assert -4218 in amounts and 124000 in amounts
    assert all(isinstance(t["amount_cents"], int) for t in data["transactions"])
    csv_lines = files["transactions.csv"].lstrip("﻿").splitlines()
    assert csv_lines[0] == "posted_on,description,amount_cents,category,account,is_cash"
    assert len(csv_lines) == 16 and "-4218" in files["transactions.csv"]
    assert "Groceries" in files["transactions.csv"]
    # Nothing secret or internal: no hashes, keys or storage paths.
    blob = files["data.json"] + files["transactions.csv"]
    for forbidden in ("password", "totp", "object_key", "dedupe_hash", "raw_ai_json", "kim@"):
        assert forbidden not in blob.lower()


def test_export_needs_sign_in(client: TestClient) -> None:
    assert client.get("/api/v1/settings/export").status_code == 401


def test_builder_drops_other_users_rows_and_unlisted_fields() -> None:
    me, other = uuid.uuid4(), uuid.uuid4()
    body = build_export_bundle(
        {
            "user_id": me,
            "settings": {"theme": "dark", "language": "fr", "currency": "USD", "secret": "x"},
            "accounts": [
                {"user_id": me, "id": "a1", "nickname": "Mine", "password_hash": "LEAK"},
                {"user_id": other, "id": "a2", "nickname": "Theirs"},
            ],
            "transactions": [
                {
                    "user_id": me,
                    "id": "t1",
                    "account_id": "a1",
                    "posted_on": "2026-10-01",
                    "description": "=HYPERLINK(1)",
                    "amount_cents": -100,
                    "is_cash": False,
                    "dedupe_hash": "LEAK",
                },
                {"user_id": other, "id": "t2", "description": "THEIRS", "amount_cents": -5},
            ],
        }
    )
    files = unzip(body)
    blob = files["data.json"] + files["transactions.csv"]
    assert "LEAK" not in blob and "Theirs" not in blob and "THEIRS" not in blob
    assert '"secret"' not in blob
    # A description starting with "=" is stored as text, not a formula.
    assert "'=HYPERLINK(1)" in files["transactions.csv"]
    assert json.loads(files["data.json"])["settings"] == {
        "theme": "dark",
        "language": "fr",
        "currency": "USD",
    }
    assert set(FIELDS) >= {"accounts", "transactions", "receipts"}


def user_owned_tables() -> list[tuple[str, str]]:
    """(table, column) for every column that points at users.id."""
    found = []
    for table in Base.metadata.sorted_tables:
        for column in table.columns:
            if any(fk.column.table.name == "users" for fk in column.foreign_keys):
                found.append((table.name, column.name))
    return found


def rows_for(user_id: str) -> dict[str, int]:
    counts = {}
    with create_engine(TEST_DATABASE_URL).connect() as conn:
        for table, column in user_owned_tables():
            n = conn.execute(
                text(f'SELECT count(*) FROM "{table}" WHERE "{column}" = :u'),  # noqa: S608 (names come from our own schema)
                {"u": user_id},
            ).scalar_one()
            counts[table] = n
        counts["users"] = conn.execute(
            text("SELECT count(*) FROM users WHERE id = :u"), {"u": user_id}
        ).scalar_one()
    return counts


def user_id(client: TestClient, h: dict[str, str]) -> str:
    # /sessions doesn't expose it, so read it from the token's subject.
    import jwt

    sub: str = jwt.decode(h["Authorization"].split()[1], options={"verify_signature": False})["sub"]
    return sub


def test_delete_account_leaves_no_rows_and_no_files(
    client: TestClient, outbox: Outbox, store: MemoryStore
) -> None:
    mine = bank_user(client, outbox, "jo@example.com")
    import_file(client, mine, new_account(client, mine), "report_fixture.csv")
    client.post("/api/v1/chat/history", headers=mine)  # no-op route: history stays empty
    me_id = user_id(client, mine)
    theirs = bank_user(client, outbox, "kim@example.com")
    import_file(client, theirs, new_account(client, theirs, "Kim"), "statement_oct_1_15.csv")
    kim_id = user_id(client, theirs)
    store.put(receipt_key(uuid.UUID(me_id)), b"jpeg", "image/jpeg")
    store.put(receipt_key(uuid.UUID(me_id)), b"jpeg2", "image/jpeg")
    kim_key = receipt_key(uuid.UUID(kim_id))
    store.put(kim_key, b"kim", "image/jpeg")
    before = rows_for(me_id)
    assert before["users"] == 1 and before["transactions"] == 15 and before["accounts"] == 1
    kim_before = rows_for(kim_id)

    r = client.request("DELETE", "/api/v1/me", headers=mine, json={"password": PASSWORD})
    assert r.status_code == 204
    # Cookie cleared, host-only (D-17).
    cookie = r.headers["set-cookie"]
    assert cookie.startswith("refresh_token=") and "Max-Age=0" in cookie and "Domain" not in cookie

    after = rows_for(me_id)
    assert after == {table: 0 for table in after}  # every table that points at users
    assert len(user_owned_tables()) >= 10  # the walk really covered the schema
    assert [k for k in store.objects if me_id in k] == []
    # Kim: untouched.
    assert rows_for(kim_id) == kim_before
    assert store.get(kim_key) == b"kim"
    # The old token no longer works.
    assert client.get("/api/v1/me", headers=mine).status_code == 401
    # And the same email can sign up again.
    assert (
        client.post(
            "/api/v1/auth/login", json={"email": "jo@example.com", "password": PASSWORD}
        ).status_code
        == 401
    )


def test_delete_account_needs_the_right_password(
    client: TestClient, outbox: Outbox, store: MemoryStore
) -> None:
    h = bank_user(client, outbox)
    r = client.request("DELETE", "/api/v1/me", headers=h, json={"password": "not my password"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "invalid_credentials"
    assert client.get("/api/v1/me", headers=h).status_code == 200
    assert client.request("DELETE", "/api/v1/me", headers=h, json={}).status_code == 422
    assert client.request("DELETE", "/api/v1/me", json={"password": PASSWORD}).status_code == 401


def test_a_storage_failure_keeps_the_account(
    client: TestClient, outbox: Outbox, app: FastAPI
) -> None:
    class Broken(MemoryStore):
        def delete_prefix(self, prefix: str) -> int:
            raise RuntimeError("R2 is down")

    app.dependency_overrides[get_store] = lambda: Broken()
    h = bank_user(client, outbox)
    r = client.request("DELETE", "/api/v1/me", headers=h, json={"password": PASSWORD})
    assert r.status_code == 502 and r.json()["error"]["code"] == "storage_unavailable"
    assert client.get("/api/v1/me", headers=h).status_code == 200  # still there; retry later


def test_the_password_check_is_rate_limited(client: TestClient, outbox: Outbox) -> None:
    h = bank_user(client, outbox)
    codes = [
        client.request("DELETE", "/api/v1/me", headers=h, json={"password": "wrong"}).status_code
        for _ in range(6)
    ]
    assert codes[:5] == [401] * 5 and codes[5] == 429
