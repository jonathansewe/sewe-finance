"""GET /reports/*: the numbers behind the Reports screen, and file exports.

Every endpoint takes the same query: a period (day, week, month, year, or
custom with from/to) around a reference day `on` (default today), plus
optional filters (account, category or "none", type) and a `currency`
(default USD): each report covers one currency, never a mix (M12). The math lives in
services/reports.py so the AI chat (M7) reuses it exactly.
"""

import uuid
from dataclasses import dataclass
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_session
from app.errors import ApiError
from app.models import Account, Category, User, UserSettings
from app.schemas.reports import (
    ByCategoryOut,
    CategoryTotalOut,
    CurrenciesOut,
    MerchantOut,
    SubscriptionOut,
    SummaryOut,
    TopMerchantsOut,
    TrendOut,
    TrendPoint,
)
from app.security.deps import require_totp
from app.services import exports
from app.services import reports as svc
from app.services.currency import Currency
from app.services.report_text import category_name

router = APIRouter(prefix="/reports", tags=["reports"])


@dataclass
class Query_:
    start: date
    end: date
    on: date
    period: svc.Period
    filters: svc.Filters


def report_query(
    period: svc.Period = "month",
    on: date | None = None,
    date_from: date | None = Query(default=None, alias="from"),  # noqa: B008
    date_to: date | None = Query(default=None, alias="to"),  # noqa: B008
    account: uuid.UUID | None = None,
    category: str | None = Query(default=None, description="A category id, or 'none'"),  # noqa: B008
    type: svc.Kind | None = None,  # noqa: A002 (the SPEC's query name)
    currency: Currency = "USD",
) -> Query_:
    start, end = svc.period_range(period, on, date_from, date_to)
    chosen: uuid.UUID | Literal["none"] | None = None
    if category == "none":
        chosen = "none"
    elif category:
        try:
            chosen = uuid.UUID(category)
        except ValueError:
            raise ApiError(422, "validation_error", "Invalid fields: category") from None
    filters = svc.Filters(account=account, category=chosen, kind=type, currency=currency)
    return Query_(start, end, on or end, period, filters)


@router.get("/summary", response_model=SummaryOut)
def summary(
    q: Query_ = Depends(report_query),  # noqa: B008
    user: User = Depends(require_totp),  # noqa: B008
    db: Session = Depends(get_session),  # noqa: B008
) -> SummaryOut:
    t = svc.totals(svc.load_rows(db, user.id, q.start, q.end, q.filters))
    return SummaryOut(start=q.start, end=q.end, currency=q.filters.currency, **t.__dict__)


@router.get("/by-category", response_model=ByCategoryOut)
def by_category(
    q: Query_ = Depends(report_query),  # noqa: B008
    user: User = Depends(require_totp),  # noqa: B008
    db: Session = Depends(get_session),  # noqa: B008
) -> ByCategoryOut:
    items = svc.by_category(svc.load_rows(db, user.id, q.start, q.end, q.filters))
    return ByCategoryOut(
        start=q.start,
        end=q.end,
        currency=q.filters.currency,
        total_spent_cents=sum(i.spent_cents for i in items),
        items=[CategoryTotalOut(**i.__dict__) for i in items],
    )


@router.get("/trend", response_model=TrendOut)
def trend(
    count: int = Query(default=6, description="6 or 12 periods"),  # noqa: B008
    q: Query_ = Depends(report_query),  # noqa: B008
    user: User = Depends(require_totp),  # noqa: B008
    db: Session = Depends(get_session),  # noqa: B008
) -> TrendOut:
    if count not in (6, 12):
        raise ApiError(422, "validation_error", "Invalid fields: count")
    points = [
        TrendPoint(**p.__dict__) for p in svc.trend(db, user.id, q.period, q.on, count, q.filters)
    ]
    return TrendOut(currency=q.filters.currency, items=points)


@router.get("/top-merchants", response_model=TopMerchantsOut)
def top_merchants(
    limit: int = Query(default=5, ge=1, le=20),  # noqa: B008
    q: Query_ = Depends(report_query),  # noqa: B008
    user: User = Depends(require_totp),  # noqa: B008
    db: Session = Depends(get_session),  # noqa: B008
) -> TopMerchantsOut:
    items = svc.top_merchants(svc.load_rows(db, user.id, q.start, q.end, q.filters), limit)
    return TopMerchantsOut(
        start=q.start,
        end=q.end,
        currency=q.filters.currency,
        items=[MerchantOut(**m.__dict__) for m in items],
    )


@router.get("/subscriptions", response_model=list[SubscriptionOut])
def subscriptions(
    on: date | None = None,
    currency: Currency = "USD",
    user: User = Depends(require_totp),  # noqa: B008
    db: Session = Depends(get_session),  # noqa: B008
) -> list[SubscriptionOut]:
    found = svc.subscriptions(db, user.id, on, currency)
    return [SubscriptionOut(currency=currency, **s.__dict__) for s in found]


@router.get("/currencies", response_model=CurrenciesOut)
def currencies(
    user: User = Depends(require_totp),  # noqa: B008
    db: Session = Depends(get_session),  # noqa: B008
) -> CurrenciesOut:
    """The app shows a currency switcher on Reports only when this has 2+ items."""
    return CurrenciesOut(items=svc.currencies(db, user.id))  # type: ignore[arg-type]


@router.get("/export")
def export(
    format: Literal["csv", "pdf"] = "csv",  # noqa: A002 (the SPEC's query name)
    q: Query_ = Depends(report_query),  # noqa: B008
    user: User = Depends(require_totp),  # noqa: B008
    db: Session = Depends(get_session),  # noqa: B008
) -> Response:
    language = (
        db.scalar(select(UserSettings.language).where(UserSettings.user_id == user.id)) or "en"
    )
    names = _category_names(db, user, language)
    rows = svc.load_rows(db, user.id, q.start, q.end, q.filters)
    currency = q.filters.currency
    stem = f"sewe-{q.start.isoformat()}-{q.end.isoformat()}"
    if currency != "USD":  # keeps the dollar file name it always had
        stem += f"-{currency}"
    if format == "csv":
        accounts = {
            a.id: a.nickname for a in db.scalars(select(Account).where(Account.user_id == user.id))
        }
        body = exports.csv_bytes(rows, names, accounts, language, currency)
        media, name = "text/csv; charset=utf-8", f"{stem}.csv"
    else:
        body = exports.pdf_bytes(
            q.start,
            q.end,
            svc.totals(rows),
            svc.by_category(rows),
            svc.top_merchants(rows),
            svc.subscriptions(db, user.id, q.end, currency),
            names,
            language,
            currency,
        )
        media, name = "application/pdf", f"{stem}.pdf"
    return Response(
        content=body,
        media_type=media,
        headers={
            "Content-Disposition": f'attachment; filename="{name}"',
            "Cache-Control": "no-store",  # financial data: never cache
        },
    )


def _category_names(db: Session, user: User, language: str) -> dict[uuid.UUID | None, str]:
    names: dict[uuid.UUID | None, str] = {None: category_name(None, None, language)}
    for c in db.scalars(
        select(Category).where((Category.user_id.is_(None)) | (Category.user_id == user.id))
    ):
        names[c.id] = category_name(c.name_key, c.custom_name, language)
    return names
