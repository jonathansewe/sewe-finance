"""Statement import end to end (SPEC 7.1, M3 acceptance criteria)."""

import json

from fastapi.testclient import TestClient

from app.services.builtin_categories import builtin_id
from tests.banking_helpers import (
    FIXTURES,
    all_transactions,
    bank_user,
    import_file,
    new_account,
    upload,
)
from tests.conftest import Outbox, bearer, signup_and_verify


def test_bank_routes_require_two_factor(client: TestClient, outbox: Outbox) -> None:
    headers = bearer(signup_and_verify(client, outbox, "jo@example.com")["access_token"])
    r = client.post("/api/v1/accounts", headers=headers, json={"nickname": "X", "type": "checking"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "totp_required"
    assert client.get("/api/v1/transactions", headers=headers).status_code == 403


def test_preview_then_confirm_imports_every_row(client: TestClient, outbox: Outbox) -> None:
    h = bank_user(client, outbox)
    account = new_account(client, h)
    r = upload(client, h, account, "statement_oct_1_15.csv")
    preview = r.json()
    assert preview["status"] == "ready"
    assert (preview["row_count"], preview["new_count"], preview["duplicate_count"]) == (8, 8, 0)
    assert preview["already_imported_on"] is None
    assert preview["rows"][0] == {
        "posted_on": "2026-10-01",
        "description": "KEY FOOD #212",
        "amount_cents": -4218,
        "is_duplicate": False,
        # Built-in keyword rule (M4): KEY FOOD → Groceries.
        "category_id": str(builtin_id("groceries")),
    }
    # Nothing is saved as a transaction until confirm.
    assert all_transactions(client, h) == []
    r = client.post(f"/api/v1/imports/{preview['import_id']}/confirm", headers=h)
    body = r.json()
    assert (body["imported"], body["skipped_duplicates"]) == (8, 0)
    assert body["account"]["import_format"] == "csv"
    assert body["account"]["current_balance_cents"] == -4218 - 290 * 4 + 124000 - 15000 - 1199


def test_two_identical_omny_rides_same_day_are_both_kept(
    client: TestClient, outbox: Outbox
) -> None:
    h = bank_user(client, outbox)
    account = new_account(client, h)
    import_file(client, h, account, "statement_oct_1_15.csv")
    rides = [t for t in all_transactions(client, h) if t["posted_on"] == "2026-10-03"]
    assert [t["amount_cents"] for t in rides] == [-290, -290]


def test_reimporting_the_same_file_adds_zero_rows(client: TestClient, outbox: Outbox) -> None:
    h = bank_user(client, outbox)
    account = new_account(client, h)
    first = import_file(client, h, account, "statement_oct_1_15.csv")
    preview = upload(client, h, account, "statement_oct_1_15.csv").json()
    assert (preview["new_count"], preview["duplicate_count"]) == (0, 8)
    assert all(row["is_duplicate"] for row in preview["rows"])
    assert preview["already_imported_on"] is not None  # "you imported this exact file on…"
    r = client.post(f"/api/v1/imports/{preview['import_id']}/confirm", headers=h)
    assert (r.json()["imported"], r.json()["skipped_duplicates"]) == (0, 8)
    assert r.json()["account"]["current_balance_cents"] == first["account"]["current_balance_cents"]
    assert len(all_transactions(client, h)) == 8


def test_overlapping_statements_no_duplicates_no_losses(client: TestClient, outbox: Outbox) -> None:
    h = bank_user(client, outbox)
    account = new_account(client, h)
    import_file(client, h, account, "statement_oct_1_15.csv")
    second = import_file(client, h, account, "statement_oct_10_31.csv")
    # Oct 10, 12 (×2), 15 are already there; the 3rd Oct-12 ride, Dos Toros
    # and the Oct 31 payroll are new.
    assert (second["imported"], second["skipped_duplicates"]) == (3, 4)
    rows = all_transactions(client, h)
    assert len(rows) == 11  # the union of both statements
    assert sum(1 for t in rows if t["posted_on"] == "2026-10-12") == 3
    assert sum(1 for t in rows if t["description"].startswith("Zelle")) == 1


def test_ofx_dedupes_by_fitid(client: TestClient, outbox: Outbox) -> None:
    h = bank_user(client, outbox)
    account = new_account(client, h)
    first = import_file(client, h, account, "sample_v1.ofx")
    assert first["imported"] == 4 and first["account"]["last4"] is None
    # The same FITIDs with different text (banks do edit descriptions).
    edited = (FIXTURES / "sample_v1.ofx").read_bytes().replace(b"SPOTIFY USA", b"SPOTIFY P1234")
    again = import_file(client, h, account, "sample_v1.ofx", edited)
    assert (again["imported"], again["skipped_duplicates"]) == (0, 4)


def test_ofx_without_fitid_falls_back_to_rule_b(client: TestClient, outbox: Outbox) -> None:
    h = bank_user(client, outbox)
    account = new_account(client, h)
    first = import_file(client, h, account, "no_fitid.qfx")
    assert first["imported"] == 4  # both FITID-less rides kept
    again = import_file(client, h, account, "no_fitid.qfx")
    assert again["imported"] == 0


def test_ofx_statement_balance_anchors_the_account(client: TestClient, outbox: Outbox) -> None:
    h = bank_user(client, outbox)
    account = new_account(client, h)
    body = import_file(client, h, account, "sample_v1.ofx")["account"]
    assert body["current_balance_cents"] == 253125
    assert (body["balance_source"], body["balance_as_of"]) == ("statement", "2026-10-31")


def test_csv_into_ofx_account_is_refused(client: TestClient, outbox: Outbox) -> None:
    h = bank_user(client, outbox)
    account = new_account(client, h)
    import_file(client, h, account, "sample_v1.ofx")
    r = upload(client, h, account, "statement_oct_1_15.csv")
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "account_format_locked"
    assert r.json()["error"]["details"] == {"format": "OFX"}


def test_ofx_into_csv_account_is_refused(client: TestClient, outbox: Outbox) -> None:
    h = bank_user(client, outbox)
    account = new_account(client, h)
    import_file(client, h, account, "statement_oct_1_15.csv")
    r = upload(client, h, account, "sample_v1.ofx")
    assert r.status_code == 409 and r.json()["error"]["code"] == "account_format_locked"


def test_qfx_counts_as_ofx_for_the_lock(client: TestClient, outbox: Outbox) -> None:
    h = bank_user(client, outbox)
    account = new_account(client, h)
    import_file(client, h, account, "sample_v1.ofx")
    assert upload(client, h, account, "no_fitid.qfx").status_code == 200


def test_racing_previews_in_two_formats_only_one_confirms(
    client: TestClient, outbox: Outbox
) -> None:
    h = bank_user(client, outbox)
    account = new_account(client, h)
    csv_preview = upload(client, h, account, "statement_oct_1_15.csv").json()["import_id"]
    ofx_preview = upload(client, h, account, "sample_v1.ofx").json()["import_id"]
    assert client.post(f"/api/v1/imports/{csv_preview}/confirm", headers=h).status_code == 200
    r = client.post(f"/api/v1/imports/{ofx_preview}/confirm", headers=h)
    assert r.status_code == 409 and r.json()["error"]["code"] == "account_format_locked"
    assert len(all_transactions(client, h)) == 8
    # The refused preview is still a preview (nothing half-applied).
    statuses = {i["id"]: i["status"] for i in client.get("/api/v1/imports", headers=h).json()}
    assert statuses[ofx_preview] == "preview"


def test_confirm_runs_once(client: TestClient, outbox: Outbox) -> None:
    h = bank_user(client, outbox)
    account = new_account(client, h)
    import_id = upload(client, h, account, "statement_oct_1_15.csv").json()["import_id"]
    assert client.post(f"/api/v1/imports/{import_id}/confirm", headers=h).status_code == 200
    r = client.post(f"/api/v1/imports/{import_id}/confirm", headers=h)
    assert r.status_code == 409 and r.json()["error"]["code"] == "import_already_confirmed"


def test_ambiguous_csv_asks_for_a_mapping_then_remembers_it(
    client: TestClient, outbox: Outbox
) -> None:
    h = bank_user(client, outbox)
    account = new_account(client, h)
    r = upload(client, h, account, "ambiguous_dates.csv")
    body = r.json()
    assert body["status"] == "mapping_required"
    assert body["columns"] == ["Date", "Libellé", "Montant"]
    assert body["sample"][0] == ["03/04/2026", "CARREFOUR CITY", "-12,50"]
    mapping = {**body["suggested"], "date_format": "%d/%m/%Y"}
    r = upload(client, h, account, "ambiguous_dates.csv", mapping=json.dumps(mapping))
    assert r.json()["status"] == "ready"
    assert r.json()["rows"][0]["posted_on"] == "2026-04-03"
    # Same bank layout next month: no question asked.
    again = upload(client, h, account, "ambiguous_dates.csv").json()
    assert again["status"] == "ready" and again["rows"][0]["posted_on"] == "2026-04-03"


def test_bad_mapping_is_a_clear_error(client: TestClient, outbox: Outbox) -> None:
    h = bank_user(client, outbox)
    account = new_account(client, h)
    bad = json.dumps({"date_column": 0, "description_column": 0, "date_format": "%Y-%m-%d"})
    r = upload(client, h, account, "statement_oct_1_15.csv", mapping=bad)
    assert r.status_code == 422 and r.json()["error"]["code"] == "csv_mapping_invalid"
    r = upload(client, h, account, "statement_oct_1_15.csv", mapping="[1, 2]")
    assert r.status_code == 422


def test_unreadable_row_reports_its_line(client: TestClient, outbox: Outbox) -> None:
    h = bank_user(client, outbox)
    account = new_account(client, h)
    r = upload(client, h, account, "bad_row.csv")
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "csv_row_invalid"
    assert r.json()["error"]["details"] == {"row": 5}


def test_file_limits(client: TestClient, outbox: Outbox) -> None:
    h = bank_user(client, outbox)
    account = new_account(client, h)
    big = b"Date,Description,Amount\n" + b"2026-10-01,X,1.00\n" * 300_000  # > 5 MB
    r = upload(client, h, account, "big.csv", data=big)
    assert r.status_code == 413 and r.json()["error"]["code"] == "file_too_large"
    r = upload(client, h, account, "statement.pdf", data=b"%PDF-1.7 ...")
    assert r.status_code == 415 and r.json()["error"]["code"] == "file_type_unsupported"
    r = upload(client, h, account, "empty.csv", data=b"   ")
    assert r.status_code == 422


def test_preview_needs_a_file_and_an_account(client: TestClient, outbox: Outbox) -> None:
    h = bank_user(client, outbox)
    r = client.post("/api/v1/imports/preview", headers=h, data={"account_id": "x"}, files={})
    assert r.status_code == 422
    r = upload(client, h, "not-a-uuid", "statement_oct_1_15.csv")
    assert r.status_code == 422


def test_preview_from_a_browser_needs_the_right_origin(web: TestClient, outbox: Outbox) -> None:
    h = bank_user(web, outbox)
    account = new_account(web, h)
    r = upload(web, {**h, "Origin": "https://jonathansewe.com"}, account, "statement_oct_1_15.csv")
    assert r.status_code == 403 and r.json()["error"]["code"] == "origin_not_allowed"
    assert upload(web, h, account, "statement_oct_1_15.csv").status_code == 200
