"""Every total SEWE shows comes from here (SPEC 7.3): Reports and, in M7,
the AI chat call these same functions, so they can never disagree.

Definitions (D-67):
- A row's *kind* is its category's kind (expense / income / transfer).
  An Uncategorized row counts as expense if money went out, income if in.
- *Spent* = minus the sum of expense rows, so a refund in an expense
  category lowers spending. *Income* = the sum of income rows. Transfers
  (your own accounts, family) are in neither: moving money isn't spending.
- All sums are integer cents. Periods are inclusive calendar ranges; a week
  runs Monday to Sunday.
- Every report covers one currency (M12, D-87): rows are filtered by their
  account's currency, so dollars, euros and CFA francs are never added up.
"""

import calendar
import statistics
import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Literal, cast

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import clock
from app.errors import ApiError
from app.models import Account, Category, Transaction
from app.services.currency import Currency
from app.services.merchant import merchant_key

Period = Literal["day", "week", "month", "year", "custom"]
Kind = Literal["expense", "income", "transfer"]
MAX_CUSTOM_DAYS = 366 * 5
CADENCES = (7, 14, 30, 365)
CADENCE_SLACK = 3
AMOUNT_SLACK = 0.10


# --- periods ---------------------------------------------------------------------


def period_range(
    period: Period, on: date | None = None, start: date | None = None, end: date | None = None
) -> tuple[date, date]:
    """The inclusive date range of the period that contains `on` (default: today)."""
    if period == "custom":
        if start is None or end is None:
            raise ApiError(422, "period_dates_required", "A custom period needs from and to")
        if end < start or (end - start).days > MAX_CUSTOM_DAYS:
            raise ApiError(422, "period_invalid", "From must be before to, at most 5 years apart")
        return start, end
    day = on or clock.utcnow().date()
    if period == "day":
        return day, day
    if period == "week":
        monday = day - timedelta(days=day.weekday())
        return monday, monday + timedelta(days=6)
    if period == "month":
        last = calendar.monthrange(day.year, day.month)[1]
        return day.replace(day=1), day.replace(day=last)
    return date(day.year, 1, 1), date(day.year, 12, 31)


def previous_periods(period: Period, on: date, count: int) -> list[tuple[date, date]]:
    """The `count` periods ending with the one containing `on`, oldest first."""
    if period == "custom":
        raise ApiError(422, "period_invalid", "Trends need day, week, month or year")
    ranges: list[tuple[date, date]] = []
    cursor = on
    for _ in range(count):
        start, end = period_range(period, cursor)
        ranges.append((start, end))
        cursor = start - timedelta(days=1)
    return list(reversed(ranges))


# --- rows ------------------------------------------------------------------------


@dataclass(frozen=True)
class Row:
    posted_on: date
    description: str
    amount_cents: int
    category_id: uuid.UUID | None
    kind: Kind
    account_id: uuid.UUID


@dataclass(frozen=True)
class Filters:
    account: uuid.UUID | None = None
    category: uuid.UUID | Literal["none"] | None = None
    kind: Kind | None = None
    # Not optional: a total across currencies would be a meaningless number.
    currency: Currency = "USD"


def load_rows(
    db: Session, user_id: uuid.UUID, start: date, end: date, filters: Filters | None = None
) -> list[Row]:
    filters = filters or Filters()
    query = (
        select(Transaction, Category.kind)
        .join(Account, Account.id == Transaction.account_id)
        .outerjoin(Category, Category.id == Transaction.category_id)
        .where(
            Transaction.user_id == user_id,
            Account.currency == filters.currency,
            Transaction.posted_on >= start,
            Transaction.posted_on <= end,
        )
        .order_by(Transaction.posted_on, Transaction.created_at)
    )
    if filters.account:
        query = query.where(Transaction.account_id == filters.account)
    if filters.category == "none":
        query = query.where(Transaction.category_id.is_(None))
    elif filters.category:
        query = query.where(Transaction.category_id == filters.category)
    rows = [
        Row(
            posted_on=tx.posted_on,
            description=tx.description_raw,
            amount_cents=tx.amount_cents,
            category_id=tx.category_id,
            kind=cast(Kind, kind or ("income" if tx.amount_cents > 0 else "expense")),
            account_id=tx.account_id,
        )
        for tx, kind in db.execute(query)
    ]
    return [r for r in rows if filters.kind is None or r.kind == filters.kind]


def currencies(db: Session, user_id: uuid.UUID) -> list[str]:
    """The currencies of the user's accounts, USD first, then alphabetical."""
    found = set(db.scalars(select(Account.currency).where(Account.user_id == user_id)))
    return sorted(found, key=lambda c: (c != "USD", c))


# --- totals ----------------------------------------------------------------------


@dataclass(frozen=True)
class Totals:
    spent_cents: int
    income_cents: int
    net_cents: int
    transaction_count: int


def totals(rows: Sequence[Row]) -> Totals:
    spent = -sum(r.amount_cents for r in rows if r.kind == "expense")
    income = sum(r.amount_cents for r in rows if r.kind == "income")
    return Totals(spent, income, income - spent, len(rows))


@dataclass(frozen=True)
class TrendPoint:
    start: date
    end: date
    spent_cents: int
    income_cents: int


def trend(
    db: Session,
    user_id: uuid.UUID,
    period: Period,
    on: date,
    count: int,
    filters: Filters | None = None,
) -> list[TrendPoint]:
    """Spent and income for the `count` periods ending with the one containing `on`.

    Shared by the Reports screen and the AI chat, so their trends can't differ.
    """
    points = []
    for start, end in previous_periods(period, on, count):
        t = totals(load_rows(db, user_id, start, end, filters))
        points.append(TrendPoint(start, end, t.spent_cents, t.income_cents))
    return points


@dataclass(frozen=True)
class CategoryTotal:
    category_id: uuid.UUID | None
    spent_cents: int
    count: int


def by_category(rows: Sequence[Row]) -> list[CategoryTotal]:
    """Spending per category, biggest first (expense rows only)."""
    spent: dict[uuid.UUID | None, int] = defaultdict(int)
    count: dict[uuid.UUID | None, int] = defaultdict(int)
    for r in rows:
        if r.kind == "expense":
            spent[r.category_id] -= r.amount_cents
            count[r.category_id] += 1
    items = [CategoryTotal(c, spent[c], count[c]) for c in spent]
    return sorted(items, key=lambda i: (-i.spent_cents, str(i.category_id)))


@dataclass(frozen=True)
class MerchantTotal:
    merchant: str
    spent_cents: int
    count: int


def top_merchants(rows: Sequence[Row], limit: int = 5) -> list[MerchantTotal]:
    spent: dict[str, int] = defaultdict(int)
    count: dict[str, int] = defaultdict(int)
    for r in rows:
        if r.kind == "expense":
            key = merchant_key(r.description) or r.description.casefold()
            spent[key] -= r.amount_cents
            count[key] += 1
    items = [MerchantTotal(m, spent[m], count[m]) for m in spent if spent[m] > 0]
    return sorted(items, key=lambda i: (-i.spent_cents, i.merchant))[:limit]


# --- subscriptions ---------------------------------------------------------------------


@dataclass(frozen=True)
class SubInput:
    posted_on: date
    amount_cents: int
    description: str


@dataclass(frozen=True)
class Subscription:
    merchant: str
    description: str  # the most recent raw description, for display
    typical_amount_cents: int  # positive: the median charge
    cadence_days: int
    last_seen_on: date
    next_expected_on: date
    count: int = field(default=0)


def detect_subscriptions(transactions: Sequence[SubInput]) -> list[Subscription]:
    """Same merchant, amount within 10% of the usual, every 7/14/30/365 days
    (±3), seen at least twice (SPEC 7.3). The M5 rewrite exercise."""
    groups: dict[str, list[SubInput]] = defaultdict(list)
    for t in transactions:
        if t.amount_cents < 0:
            groups[merchant_key(t.description) or t.description.casefold()].append(t)
    found: list[Subscription] = []
    for merchant, charges in groups.items():
        if len(charges) < 2:
            continue
        charges = sorted(charges, key=lambda c: c.posted_on)
        gaps = [
            (b.posted_on - a.posted_on).days for a, b in zip(charges, charges[1:], strict=False)
        ]
        cadence = next(
            (c for c in CADENCES if all(abs(g - c) <= CADENCE_SLACK for g in gaps)), None
        )
        if cadence is None:
            continue
        amounts = [-c.amount_cents for c in charges]
        typical = statistics.median_low(amounts)
        if any(abs(a - typical) > typical * AMOUNT_SLACK for a in amounts):
            continue
        last = charges[-1]
        found.append(
            Subscription(
                merchant=merchant,
                description=last.description,
                typical_amount_cents=typical,
                cadence_days=cadence,
                last_seen_on=last.posted_on,
                next_expected_on=last.posted_on + timedelta(days=cadence),
                count=len(charges),
            )
        )
    return sorted(found, key=lambda s: (-s.typical_amount_cents, s.merchant))


def subscriptions(
    db: Session, user_id: uuid.UUID, on: date | None = None, currency: Currency = "USD"
) -> list[Subscription]:
    """Detected from the last 13 months, computed on demand (D-67)."""
    end = on or clock.utcnow().date()
    rows = load_rows(db, user_id, end - timedelta(days=400), end, Filters(currency=currency))
    return detect_subscriptions(
        [SubInput(r.posted_on, r.amount_cents, r.description) for r in rows]
    )
