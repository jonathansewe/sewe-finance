"""GET /transactions: the caller's transactions, newest first, 50 per page.

Filters: date range (`from`, `to`, inclusive), one account, and `q`, a
case-insensitive text search in the description. `%` and `_` in `q` are
escaped so they're searched for literally instead of acting as wildcards.
Editing, bulk moves and cash entries arrive with categories (M4) and
receipts (M6).
"""

import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_session
from app.models import Transaction, User
from app.schemas.banking import TransactionOut, TransactionPage
from app.security.deps import require_totp

router = APIRouter(prefix="/transactions", tags=["transactions"])
PAGE_SIZE = 50


@router.get("", response_model=TransactionPage)
def list_transactions(
    date_from: date | None = Query(default=None, alias="from"),  # noqa: B008
    date_to: date | None = Query(default=None, alias="to"),  # noqa: B008
    account: uuid.UUID | None = None,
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
    if q and q.strip():
        escaped = q.strip().replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_")
        query = query.where(Transaction.description_raw.ilike(f"%{escaped}%", escape="\\"))
    query = query.order_by(
        Transaction.posted_on.desc(), Transaction.created_at.desc(), Transaction.id
    )
    rows = list(db.scalars(query.offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE + 1)))
    return TransactionPage(
        items=[
            TransactionOut(
                id=t.id,
                account_id=t.account_id,
                posted_on=t.posted_on,
                description=t.description_raw,
                amount_cents=t.amount_cents,
                is_cash=t.is_cash,
            )
            for t in rows[:PAGE_SIZE]
        ],
        page=page,
        has_more=len(rows) > PAGE_SIZE,
    )
