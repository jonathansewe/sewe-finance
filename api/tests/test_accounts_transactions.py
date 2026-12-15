"""Accounts CRUD, the transactions list, and user isolation for bank data."""

from fastapi.testclient import TestClient

from tests.banking_helpers import all_transactions, bank_user, import_file, new_account, upload
from tests.conftest import Outbox


def test_create_list_patch_delete_account(client: TestClient, outbox: Outbox) -> None:
    h = bank_user(client, outbox)
    account = new_account(client, h, "Everyday", institution_name=" Sample Bank ", last4="1234")
    listed = client.get("/api/v1/accounts", headers=h).json()
    assert listed == [
        {
            "id": account,
            "nickname": "Everyday",
            "institution_name": "Sample Bank",
            "type": "checking",
            "last4": "1234",
            "import_format": None,
            "currency": "USD",
            "current_balance_cents": 0,
            "balance_source": "transactions",
            "balance_as_of": None,
            "transaction_count": 0,
        }
    ]
    r = client.patch(
        f"/api/v1/accounts/{account}", headers=h, json={"nickname": "Main", "last4": None}
    )
    assert r.json()["nickname"] == "Main" and r.json()["last4"] is None
    import_file(client, h, account, "statement_oct_1_15.csv")
    assert client.delete(f"/api/v1/accounts/{account}", headers=h).status_code == 204
    assert client.get("/api/v1/accounts", headers=h).json() == []
    assert all_transactions(client, h) == []  # deleted with the account


def test_account_validation(client: TestClient, outbox: Outbox) -> None:
    h = bank_user(client, outbox)
    for body in (
        {"nickname": "", "type": "checking"},
        {"nickname": "X", "type": "brokerage"},
        {"nickname": "X", "type": "checking", "last4": "123456789"},  # never a full number
    ):
        assert client.post("/api/v1/accounts", headers=h, json=body).status_code == 422


def test_ofx_fills_in_last4_when_missing(client: TestClient, outbox: Outbox) -> None:
    h = bank_user(client, outbox)
    account = new_account(client, h)
    preview = upload(client, h, account, "sample_v1.ofx").json()
    assert preview["detected_last4"] == "6789"


def test_transactions_filters_and_search(client: TestClient, outbox: Outbox) -> None:
    h = bank_user(client, outbox)
    checking = new_account(client, h)
    card = new_account(client, h, "Card")
    import_file(client, h, checking, "statement_oct_1_15.csv")
    import_file(client, h, card, "sample_v2.ofx")
    assert len(all_transactions(client, h)) == 10
    assert len(all_transactions(client, h, account=card)) == 2
    in_range = all_transactions(client, h, **{"from": "2026-10-03", "to": "2026-10-05"})
    assert [t["posted_on"] for t in in_range] == ["2026-10-05", "2026-10-03", "2026-10-03"]
    assert [t["description"] for t in all_transactions(client, h, q="nyct")] == [
        "MTA*NYCT PAYGO"
    ] * 4
    assert all_transactions(client, h, q="%") == []  # % is literal, not "match all"
    newest_first = [t["posted_on"] for t in all_transactions(client, h)]
    assert newest_first == sorted(newest_first, reverse=True)


def test_pagination(client: TestClient, outbox: Outbox) -> None:
    h = bank_user(client, outbox)
    account = new_account(client, h)
    rows = "".join(f"2026-09-{d:02d},SHOP {i},-1.00\n" for i in range(120) for d in [1 + i % 28])
    import_file(client, h, account, "many.csv", ("Date,Description,Amount\n" + rows).encode())
    page1 = client.get("/api/v1/transactions", headers=h).json()
    assert len(page1["items"]) == 50 and page1["has_more"] is True
    page3 = client.get("/api/v1/transactions", headers=h, params={"page": 3}).json()
    assert len(page3["items"]) == 20 and page3["has_more"] is False
    assert len({t["id"] for t in all_transactions(client, h)}) == 120


def test_users_never_see_each_others_bank_data(client: TestClient, outbox: Outbox) -> None:
    a = bank_user(client, outbox, "a@example.com")
    b = bank_user(client, outbox, "b@example.com")
    a_account = new_account(client, a)
    a_import = upload(client, a, a_account, "statement_oct_1_15.csv").json()["import_id"]
    # B can't upload into, confirm, rename or delete A's things: 404 like a made-up id.
    assert upload(client, b, a_account, "statement_oct_1_15.csv").status_code == 404
    assert client.post(f"/api/v1/imports/{a_import}/confirm", headers=b).status_code == 404
    assert (
        client.patch(f"/api/v1/accounts/{a_account}", headers=b, json={"nickname": "x"}).status_code
        == 404
    )
    assert client.delete(f"/api/v1/accounts/{a_account}", headers=b).status_code == 404
    client.post(f"/api/v1/imports/{a_import}/confirm", headers=a)
    assert client.get("/api/v1/accounts", headers=b).json() == []
    assert client.get("/api/v1/imports", headers=b).json() == []
    assert all_transactions(client, b) == []
    assert all_transactions(client, b, account=a_account) == []
    assert len(all_transactions(client, a)) == 8
