"""GET /transactions: the caller's transactions, newest first, 50 per page.

Filters: date range (`from`, `to`, inclusive), one account, and `q`, a
case-insensitive text search in the description. `%` and `_` in `q` are
escaped so they're searched for literally instead of acting as wildcards.
`category=none` lists Uncategorized rows. PATCH sets one row's category by
hand and suggests a merchant rule; bulk-categorize moves many at once
(M4). Cash entries arrive with receipts (M6).
"""

import uuid
from datetime import date
from typing import cast

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app.db import get_session
from app.errors import ApiError
from app.models import Transaction, User
from app.routers.categories import visible_category
from app.schemas.banking import CategorySource, TransactionOut, TransactionPage
from app.schemas.categories import BulkCategorize, BulkResult, RuleSuggestion, TransactionPatch
from app.schemas.receipts import CashIn
from app.security.deps import require_totp
from app.services.currency import Currency
from app.services.merchant import merchant_key
from app.services.receipts import add_cash_transaction
from app.services.rules import rule_matches

router = APIRouter(prefix="/transactions", tags=["transactions"])
PAGE_SIZE = 50


@router.get("", response_model=TransactionPage)
def list_transactions(
    date_from: date | None = Query(default=None, alias="from"),  # noqa: B008
    date_to: date | None = Query(default=None, alias="to"),  # noqa: B008
    account: uuid.UUID | None = None,
    category: str | None = Query(default=None, description="A category id, or 'none'"),  # noqa: B008
    q: str | None = Query(default=None, max_length=100),  # noqa: B008
    page: int = Query(default=1, ge=1, le=10_000),  # noqa: B008
    user: User = Depends(require_totp),  # noqa: B008
    db: Session = Depends(get_session),  # noqa: B008
) -> TransactionPage:
    query = select(Transaction).where(Transaction.user_id == user.id)
    if date_from:
        query = query.where(Transaction.posted_on >= date_from)
    if date_to:
        query = query.where(Transaction.posted_on <= date_to)
    if account:
        query = query.where(Transaction.account_id == account)
    if category == "none":
        query = query.where(Transaction.category_id.is_(None))
    elif category:
        try:
            query = query.where(Transaction.category_id == uuid.UUID(category))
        except ValueError:
            raise ApiError(422, "validation_error", "Invalid fields: category") from None
    if q and q.strip():
        escaped = q.strip().replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_")
        query = query.where(Transaction.description_raw.ilike(f"%{escaped}%", escape="\\"))
    query = query.order_by(
        Transaction.posted_on.desc(), Transaction.created_at.desc(), Transaction.id
    )
    rows = list(db.scalars(query.offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE + 1)))
    return TransactionPage(
        items=[transaction_out(t) for t in rows[:PAGE_SIZE]],
        page=page,
        has_more=len(rows) > PAGE_SIZE,
    )


def transaction_out(t: Transaction) -> TransactionOut:
    return TransactionOut(
        id=t.id,
        account_id=t.account_id,
        posted_on=t.posted_on,
        description=t.description_raw,
        amount_cents=t.amount_cents,
        currency=cast(Currency, t.account.currency),
        is_cash=t.is_cash,
        category_id=t.category_id,
        category_source=cast(CategorySource | None, t.category_source),
    )


class PatchResult(BaseModel):
    transaction: TransactionOut
    rule_suggestion: RuleSuggestion | None


@router.patch("/{transaction_id}", response_model=PatchResult)
def patch_transaction(
    transaction_id: uuid.UUID,
    body: TransactionPatch,
    user: User = Depends(require_totp),  # noqa: B008
    db: Session = Depends(get_session),  # noqa: B008
) -> PatchResult:
    tx = db.scalar(
        select(Transaction).where(Transaction.id == transaction_id, Transaction.user_id == user.id)
    )
    if tx is None:
        raise ApiError(404, "transaction_not_found", "No such transaction")
    if body.category_id is not None:
        visible_category(db, user, body.category_id)
    tx.category_id = body.category_id
    # A hand-made choice: no rule or AI will overwrite it.
    tx.category_source = "user" if body.category_id else None
    db.commit()
    return PatchResult(transaction=transaction_out(tx), rule_suggestion=_suggest(db, user, tx))


def _suggest(db: Session, user: User, tx: Transaction) -> RuleSuggestion | None:
    """'Apply to all from this merchant?' Only if other rows would move."""
    key = merchant_key(tx.description_raw)
    if tx.category_id is None or len(key) < 3:
        return None
    others = db.scalars(
        select(Transaction).where(
            Transaction.user_id == user.id,
            Transaction.id != tx.id,
            or_(Transaction.category_source.is_(None), Transaction.category_source != "user"),
            or_(Transaction.category_id.is_(None), Transaction.category_id != tx.category_id),
        )
    )
    count = sum(1 for o in others if rule_matches("contains", key, o.description_raw))
    return RuleSuggestion(pattern=key, matching_count=count) if count else None


@router.post("/bulk-categorize", response_model=BulkResult)
def bulk_categorize(
    body: BulkCategorize,
    user: User = Depends(require_totp),  # noqa: B008
    db: Session = Depends(get_session),  # noqa: B008
) -> BulkResult:
    if body.category_id is not None:
        visible_category(db, user, body.category_id)
    result = db.execute(
        update(Transaction)
        .where(Transaction.user_id == user.id, Transaction.id.in_(body.transaction_ids))
        .values(
            category_id=body.category_id,
            category_source="user" if body.category_id else None,
        )
        .returning(Transaction.id)
    )
    updated = len(result.all())  # other users' ids simply don't match
    db.commit()
    return BulkResult(updated=updated)


@router.post("/cash", response_model=TransactionOut, status_code=201)
def add_cash(
    body: CashIn,
    user: User = Depends(require_totp),  # noqa: B008
    db: Session = Depends(get_session),  # noqa: B008
) -> TransactionOut:
    """Cash spent without a receipt photo (SPEC 7.4, 8)."""
    if body.category_id is not None:
        visible_category(db, user, body.category_id)
    tx = add_cash_transaction(
        db,
        user,
        description=" ".join(body.description.split()),
        amount_cents=-body.amount_cents,
        posted_on=body.posted_on,
        category_id=body.category_id,
    )
    db.commit()
    return transaction_out(tx)
