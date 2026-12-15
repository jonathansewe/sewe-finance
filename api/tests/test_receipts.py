"""Receipts end to end (SPEC 7.4, M6 acceptance), with a fake AI and the
in-memory store: no paid API, no R2, nothing on disk."""

import io
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from app.ai.provider import AiItem, ReceiptReading, get_ai_provider
from app.services.builtin_categories import builtin_id
from app.services.storage import MemoryStore, get_store
from tests.banking_helpers import all_transactions, bank_user, import_file, new_account
from tests.conftest import FrozenClock, Outbox


class FakeAi:
    def __init__(self, reading: ReceiptReading | None) -> None:
        self.reading = reading
        self.photos: list[bytes] = []

    def categorize(self, items: list[AiItem], categories: list[str]) -> dict[str, str]:
        return {}

    def read_receipt(self, jpeg: bytes) -> ReceiptReading | None:
        self.photos.append(jpeg)
        return self.reading


KEY_FOOD = ReceiptReading(
    "KEY FOOD #212",
    "42.18",
    "2026-10-01",
    "card",
    [{"description": "MILK", "amount": "3.49"}],
    {"merchant": "KEY FOOD #212"},
)


@pytest.fixture
def store(app: FastAPI) -> MemoryStore:
    s = MemoryStore()
    app.dependency_overrides[get_store] = lambda: s
    return s


@pytest.fixture
def ai(app: FastAPI) -> Iterator[FakeAi]:
    fake = FakeAi(KEY_FOOD)
    app.dependency_overrides[get_ai_provider] = lambda: fake
    yield fake


def jpeg() -> bytes:
    out = io.BytesIO()
    img = Image.new("RGB", (800, 1200), "white")
    exif = img.getexif()
    exif[0x8825] = {1: "N", 2: (40.0, 44.0, 0.0)}  # GPS
    img.save(out, format="JPEG", exif=exif)
    return out.getvalue()


def scan(client: TestClient, h: dict[str, str], data: bytes | None = None) -> Any:
    r = client.post(
        "/api/v1/receipts/scan", headers=h, files={"image": ("r.jpg", data or jpeg(), "image/jpeg")}
    )
    return r


def test_scan_reads_the_receipt_and_stores_a_clean_photo(
    client: TestClient, outbox: Outbox, store: MemoryStore, ai: FakeAi
) -> None:
    h = bank_user(client, outbox)
    r = scan(client, h)
    assert r.status_code == 201, r.text
    body = r.json()
    assert (
        body["merchant"],
        body["total_cents"],
        body["purchased_on"],
        body["payment_method"],
    ) == (
        "KEY FOOD #212",
        4218,
        "2026-10-01",
        "card",
    )
    assert body["status"] == "draft" and body["read_by_ai"] is True
    assert body["line_items"] == [{"description": "MILK", "amount": "3.49"}]
    [(key, (stored, kind))] = store.objects.items()
    assert kind == "image/jpeg" and stored == ai.photos[0]
    assert (
        dict(Image.open(io.BytesIO(stored)).getexif()) == {}
    )  # GPS gone before storing or sending


def test_unreadable_receipt_is_filled_in_by_hand(
    client: TestClient, outbox: Outbox, store: MemoryStore, ai: FakeAi
) -> None:
    ai.reading = None
    h = bank_user(client, outbox)
    body = scan(client, h).json()
    assert (body["merchant"], body["total_cents"], body["read_by_ai"]) == (None, None, False)
    r = client.patch(
        f"/api/v1/receipts/{body['id']}",
        headers=h,
        json={
            "merchant": "Corner Deli",
            "total_cents": 650,
            "purchased_on": "2026-10-02",
            "payment_method": "cash",
        },
    )
    assert (r.json()["merchant"], r.json()["total_cents"]) == ("Corner Deli", 650)


def test_cash_receipt_creates_exactly_one_transaction(
    client: TestClient, outbox: Outbox, store: MemoryStore, ai: FakeAi
) -> None:
    ai.reading = ReceiptReading("LUCY BAKERY", "9.50", "2026-11-17", "cash", [], {})
    h = bank_user(client, outbox)
    receipt = scan(client, h).json()
    r = client.post(f"/api/v1/receipts/{receipt['id']}/confirm", headers=h, json={"mode": "cash"})
    assert r.status_code == 200, r.text
    tx = r.json()["transaction"]
    assert (tx["description"], tx["amount_cents"], tx["posted_on"], tx["is_cash"]) == (
        "LUCY BAKERY",
        -950,
        "2026-11-17",
        True,
    )
    assert tx["category_id"] == str(builtin_id("food"))  # the "bakery" keyword
    assert len(all_transactions(client, h)) == 1
    cash = [a for a in client.get("/api/v1/accounts", headers=h).json() if a["type"] == "cash"]
    assert len(cash) == 1 and cash[0]["current_balance_cents"] == -950
    # Confirming twice can't create a second one.
    again = client.post(
        f"/api/v1/receipts/{receipt['id']}/confirm", headers=h, json={"mode": "cash"}
    )
    assert again.status_code == 409 and again.json()["error"]["code"] == "receipt_already_confirmed"
    assert len(all_transactions(client, h)) == 1


def test_card_receipt_matches_the_bank_row(
    client: TestClient, outbox: Outbox, store: MemoryStore, ai: FakeAi
) -> None:
    h = bank_user(client, outbox)
    import_file(
        client, h, new_account(client, h), "statement_oct_1_15.csv"
    )  # KEY FOOD -42.18 on Oct 1
    receipt = scan(client, h).json()
    [candidate] = receipt["candidates"]
    assert (candidate["description"], candidate["amount_cents"]) == ("KEY FOOD #212", -4218)
    r = client.post(
        f"/api/v1/receipts/{receipt['id']}/confirm",
        headers=h,
        json={"mode": "match", "transaction_id": candidate["id"]},
    )
    assert r.json()["transaction"]["id"] == candidate["id"]
    assert len(all_transactions(client, h)) == 8  # linked, nothing added
    # A second receipt for the same purchase finds no free candidate.
    assert scan(client, h).json()["candidates"] == []


def test_match_must_be_a_real_candidate(
    client: TestClient, outbox: Outbox, store: MemoryStore, ai: FakeAi
) -> None:
    h = bank_user(client, outbox)
    import_file(client, h, new_account(client, h), "statement_oct_1_15.csv")
    other = next(t for t in all_transactions(client, h) if t["description"] == "SPOTIFY USA")
    receipt = scan(client, h).json()
    r = client.post(
        f"/api/v1/receipts/{receipt['id']}/confirm",
        headers=h,
        json={"mode": "match", "transaction_id": other["id"]},
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "receipt_match_invalid"
    # The refused confirm left it a draft.
    assert client.get(f"/api/v1/receipts/{receipt['id']}", headers=h).json()["status"] == "draft"


def test_cash_needs_merchant_total_and_date(
    client: TestClient, outbox: Outbox, store: MemoryStore, ai: FakeAi
) -> None:
    ai.reading = ReceiptReading(None, None, None, "unknown", [], {})
    h = bank_user(client, outbox)
    receipt = scan(client, h).json()
    r = client.post(f"/api/v1/receipts/{receipt['id']}/confirm", headers=h, json={"mode": "cash"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "receipt_incomplete"


def test_signed_image_url_and_privacy(
    client: TestClient, outbox: Outbox, store: MemoryStore, ai: FakeAi
) -> None:
    a = bank_user(client, outbox, "a@example.com")
    b = bank_user(client, outbox, "b@example.com")
    receipt = scan(client, a).json()
    r = client.get(f"/api/v1/receipts/{receipt['id']}/image-url", headers=a)
    assert r.json()["url"].startswith("data:image/jpeg;base64,") and r.json()["expires_in"] == 300
    for method, path in [
        ("get", f"/api/v1/receipts/{receipt['id']}"),
        ("get", f"/api/v1/receipts/{receipt['id']}/image-url"),
        ("patch", f"/api/v1/receipts/{receipt['id']}"),
    ]:
        kwargs: dict[str, Any] = {"json": {"merchant": "x"}} if method == "patch" else {}
        assert getattr(client, method)(path, headers=b, **kwargs).status_code == 404
    r = client.post(f"/api/v1/receipts/{receipt['id']}/confirm", headers=b, json={"mode": "keep"})
    assert r.status_code == 404


def test_limits(client: TestClient, outbox: Outbox, store: MemoryStore, ai: FakeAi) -> None:
    h = bank_user(client, outbox)
    assert scan(client, h, b"not a photo").json()["error"]["code"] == "image_type_unsupported"
    big = b"\xff" * (10 * 1024 * 1024 + 1)
    assert scan(client, h, big).status_code == 413
    from app.services import receipts

    original = receipts.DAILY_SCANS
    receipts.DAILY_SCANS = 2
    try:
        assert scan(client, h).status_code == 201
        assert scan(client, h).status_code == 201
        r = scan(client, h)
        assert r.status_code == 429 and r.json()["error"]["code"] == "receipt_limit"
    finally:
        receipts.DAILY_SCANS = original


def test_old_drafts_are_deleted_with_their_photo(
    client: TestClient, outbox: Outbox, store: MemoryStore, ai: FakeAi, frozen_clock: FrozenClock
) -> None:
    h = bank_user(client, outbox)
    old = scan(client, h).json()
    kept = scan(client, h).json()
    client.post(f"/api/v1/receipts/{kept['id']}/confirm", headers=h, json={"mode": "keep"})
    assert len(store.objects) == 2
    from sqlalchemy import create_engine, text

    from tests.conftest import TEST_DATABASE_URL

    with create_engine(TEST_DATABASE_URL).begin() as conn:  # age every receipt by 8 days
        conn.execute(text("UPDATE receipts SET created_at = created_at - interval '8 days'"))
    frozen_clock.advance(timedelta(seconds=1).total_seconds())
    scan(client, h)  # any scan sweeps old drafts first
    assert client.get(f"/api/v1/receipts/{old['id']}", headers=h).status_code == 404
    assert (
        client.get(f"/api/v1/receipts/{kept['id']}", headers=h).status_code == 200
    )  # confirmed stays
    assert len(store.objects) == 2  # the old draft's photo went; the new scan's arrived


def test_cash_entry_without_a_receipt(client: TestClient, outbox: Outbox) -> None:
    h = bank_user(client, outbox)
    r = client.post(
        "/api/v1/transactions/cash",
        headers=h,
        json={
            "description": "  Farmers   market ",
            "amount_cents": 1200,
            "posted_on": "2026-11-20",
        },
    )
    assert r.status_code == 201
    assert (r.json()["description"], r.json()["amount_cents"], r.json()["is_cash"]) == (
        "Farmers market",
        -1200,
        True,
    )
    r = client.post(
        "/api/v1/transactions/cash",
        headers=h,
        json={"description": "x", "amount_cents": -5, "posted_on": "2026-11-20"},
    )
    assert r.status_code == 422


def test_oversized_upload_is_refused_before_reading_it(client: TestClient, outbox: Outbox) -> None:
    h = bank_user(client, outbox)
    # Content-Length already over the cap (plus form overhead): refused up front.
    huge = b"\xff" * (10 * 1024 * 1024 + 128 * 1024)
    r = scan(client, h, huge)
    assert r.status_code == 413 and r.json()["error"]["code"] == "file_too_large"


def test_scan_without_an_image_field_is_a_clear_error(client: TestClient, outbox: Outbox) -> None:
    h = bank_user(client, outbox)
    r = client.post(
        "/api/v1/receipts/scan", headers=h, files={"photo": ("r.jpg", jpeg(), "image/jpeg")}
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"


def test_a_dollar_receipt_never_matches_a_franc_row(
    client: TestClient, outbox: Outbox, store: MemoryStore, ai: FakeAi
) -> None:
    # 4218 is $42.18 on the receipt but 4,218 F CFA on this account (M12, D-89).
    h = bank_user(client, outbox)
    francs = new_account(client, h, "Ecobank", currency="XOF")
    import_file(client, h, francs, "x.csv", b"Date,Description,Amount\n2026-10-01,KEY FOOD,-4218\n")
    receipt = scan(client, h).json()
    assert receipt["candidates"] == []
    r = client.post(f"/api/v1/receipts/{receipt['id']}/confirm", headers=h, json={"mode": "cash"})
    assert r.status_code == 200 and r.json()["transaction"]["currency"] == "USD"
