"""Receipts (SPEC 7.4): scan → review → confirm as cash, or match to a card row.

Scan cleans the photo (no GPS, max 2,000 px), stores it, and asks the AI to
read it; whatever it can't read stays empty for the user to fill. Confirm
runs once per receipt (a conditional UPDATE, like imports):
  - "cash"  → a new cash transaction in the user's Cash account;
  - "match" → links the receipt to an existing card transaction;
  - "keep"  → just keeps the receipt.
`match_receipt_to_transaction` (the M6 exercise) picks the best card row:
same amount, dated within 3 days, closest date first.
"""

import hashlib
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session

from app import clock
from app.ai.provider import AiProvider, ReceiptReading
from app.errors import ApiError
from app.models import Account, Receipt, Transaction, User
from app.services.categorizer import apply_rules
from app.services.images import clean_receipt_image
from app.services.imports import recompute_balance
from app.services.money import AmountError, parse_amount_cents
from app.services.storage import ObjectStore, receipt_key

MATCH_DAYS = 3
DAILY_SCANS = 30  # SPEC 11.3: a per-user daily limit on receipt AI calls
DRAFT_DAYS = 7
# Receipt totals and cash entries are dollars for now (M12, D-89).
RECEIPT_CURRENCY = "USD"


@dataclass(frozen=True)
class Candidate:
    id: uuid.UUID
    posted_on: date
    amount_cents: int


def match_receipt_to_transaction(
    total_cents: int, purchased_on: date, candidates: Sequence[Candidate]
) -> uuid.UUID | None:
    """The card row this receipt most likely is, or None (the M6 exercise)."""
    fits = [
        c
        for c in candidates
        if c.amount_cents == -total_cents and abs((c.posted_on - purchased_on).days) <= MATCH_DAYS
    ]
    if not fits:
        return None
    best = min(fits, key=lambda c: (abs((c.posted_on - purchased_on).days), c.posted_on, str(c.id)))
    return best.id


def _parse_reading(reading: ReceiptReading | None) -> dict[str, object]:
    if reading is None:
        return {}
    fields: dict[str, object] = {}
    if reading.merchant:
        fields["merchant"] = reading.merchant.strip()[:120]
    if reading.total:
        try:
            fields["total_cents"] = abs(parse_amount_cents(reading.total))
        except AmountError:
            pass  # unreadable total: the user types it
    if reading.date:
        try:
            fields["purchased_on"] = date.fromisoformat(reading.date)
        except ValueError:
            pass
    if reading.payment_method in ("cash", "card"):
        fields["payment_method"] = reading.payment_method
    return fields


def scan(db: Session, user: User, data: bytes, store: ObjectStore, ai: AiProvider) -> Receipt:
    since = clock.utcnow() - timedelta(days=1)
    scans = db.scalar(
        select(func.count()).where(Receipt.user_id == user.id, Receipt.created_at >= since)
    )
    if (scans or 0) >= DAILY_SCANS:
        raise ApiError(429, "receipt_limit", f"Up to {DAILY_SCANS} receipt scans per day")
    cleanup_drafts(db, user, store)
    jpeg = clean_receipt_image(data)
    key = receipt_key(user.id)
    store.put(key, jpeg, "image/jpeg")
    reading = ai.read_receipt(jpeg)
    receipt = Receipt(
        user_id=user.id,
        object_key=key,
        status="draft",
        raw_ai_json=reading.raw if reading else None,
        line_items=reading.line_items if reading else None,
        **_parse_reading(reading),
    )
    db.add(receipt)
    db.commit()
    return receipt


def get_receipt(db: Session, user: User, receipt_id: uuid.UUID) -> Receipt:
    receipt = db.scalar(select(Receipt).where(Receipt.id == receipt_id, Receipt.user_id == user.id))
    if receipt is None:
        raise ApiError(404, "receipt_not_found", "No such receipt")
    return receipt


def candidates(db: Session, user: User, receipt: Receipt) -> list[Transaction]:
    """Card rows this receipt could be: same amount, ±3 days, not yet linked.

    Receipts are read in US dollars (M12, D-89), so only USD accounts qualify:
    1500 is $15.00 on a receipt but 1,500 F CFA on a franc account.
    """
    if receipt.total_cents is None or receipt.purchased_on is None:
        return []
    rows = db.scalars(
        select(Transaction)
        .join(Account, Account.id == Transaction.account_id)
        .where(
            Account.currency == RECEIPT_CURRENCY,
            Transaction.user_id == user.id,
            Transaction.amount_cents == -receipt.total_cents,
            Transaction.posted_on >= receipt.purchased_on - timedelta(days=MATCH_DAYS),
            Transaction.posted_on <= receipt.purchased_on + timedelta(days=MATCH_DAYS),
            Transaction.is_cash.is_(False),
            or_(Transaction.receipt_id.is_(None), Transaction.receipt_id == receipt.id),
        )
    )
    found = list(rows)
    best = match_receipt_to_transaction(
        receipt.total_cents,
        receipt.purchased_on,
        [Candidate(t.id, t.posted_on, t.amount_cents) for t in found],
    )
    # Best match first; the rest by date.
    return sorted(found, key=lambda t: (t.id != best, t.posted_on))


def _cash_account(db: Session, user: User) -> Account:
    account = db.scalar(
        select(Account)
        .where(
            Account.user_id == user.id,
            Account.type == "cash",
            Account.currency == RECEIPT_CURRENCY,
        )
        .order_by(Account.created_at)
    )
    if account is None:
        account = Account(
            user_id=user.id,
            nickname="Cash",
            type="cash",
            currency=RECEIPT_CURRENCY,
            current_balance_cents=0,
        )
        db.add(account)
        db.flush()
    return account


def add_cash_transaction(
    db: Session,
    user: User,
    *,
    description: str,
    amount_cents: int,
    posted_on: date,
    category_id: uuid.UUID | None,
    receipt_id: uuid.UUID | None = None,
) -> Transaction:
    """A transaction no bank will ever export: cash spent (SPEC 7.4)."""
    account = _cash_account(db, user)
    # Never collides with an import: a different prefix and a fresh id each time.
    seed = f"cash|{receipt_id or uuid.uuid4()}"
    tx = Transaction(
        user_id=user.id,
        account_id=account.id,
        posted_on=posted_on,
        description_raw=description[:500],
        amount_cents=amount_cents,
        dedupe_hash=hashlib.sha256(seed.encode()).hexdigest(),
        is_cash=True,
        receipt_id=receipt_id,
        category_id=category_id,
        category_source="user" if category_id else None,
    )
    db.add(tx)
    db.flush()
    if category_id is None:
        apply_rules(db, user, [tx])
    recompute_balance(db, account)
    return tx


def confirm(
    db: Session,
    user: User,
    receipt: Receipt,
    mode: str,
    transaction_id: uuid.UUID | None,
    category_id: uuid.UUID | None,
) -> Transaction | None:
    if mode == "cash" and (
        receipt.total_cents is None or receipt.purchased_on is None or not receipt.merchant
    ):
        raise ApiError(422, "receipt_incomplete", "A cash receipt needs a merchant, total and date")
    claimed = db.execute(
        update(Receipt)
        .where(Receipt.id == receipt.id, Receipt.status == "draft")
        .values(status="confirmed", confirmed_at=clock.utcnow())
        .returning(Receipt.id)
    ).first()
    if claimed is None:
        db.rollback()
        raise ApiError(409, "receipt_already_confirmed", "This receipt was already saved")
    tx: Transaction | None = None
    if mode == "cash":
        assert receipt.total_cents is not None and receipt.purchased_on and receipt.merchant
        receipt.payment_method = "cash"
        tx = add_cash_transaction(
            db,
            user,
            description=receipt.merchant,
            amount_cents=-receipt.total_cents,
            posted_on=receipt.purchased_on,
            category_id=category_id,
            receipt_id=receipt.id,
        )
    elif mode == "match":
        allowed = {t.id for t in candidates(db, user, receipt)}
        if transaction_id is None or transaction_id not in allowed:
            db.rollback()
            raise ApiError(
                422, "receipt_match_invalid", "That transaction doesn't match this receipt"
            )
        tx = db.get(Transaction, transaction_id)
        assert tx is not None
        tx.receipt_id = receipt.id
        receipt.payment_method = receipt.payment_method or "card"
    db.commit()
    return tx


def cleanup_drafts(db: Session, user: User, store: ObjectStore) -> int:
    """Drafts older than 7 days go, photo first (SPEC 7.4)."""
    old = list(
        db.scalars(
            select(Receipt).where(
                Receipt.user_id == user.id,
                Receipt.status == "draft",
                Receipt.created_at < clock.utcnow() - timedelta(days=DRAFT_DAYS),
            )
        )
    )
    for receipt in old:
        store.delete(receipt.object_key)
    if old:
        db.execute(delete(Receipt).where(Receipt.id.in_([r.id for r in old])))
        db.commit()
    return len(old)
