"""Responses for /reports (SPEC 7.3, 8). All money is integer cents."""

import uuid
from datetime import date

from pydantic import BaseModel

from app.services.currency import Currency


class Range(BaseModel):
    start: date
    end: date
    # Every amount in the response is in this currency's minor unit (M12).
    currency: Currency = "USD"


class SummaryOut(Range):
    spent_cents: int
    income_cents: int
    net_cents: int
    transaction_count: int


class CategoryTotalOut(BaseModel):
    category_id: uuid.UUID | None  # None = Uncategorized
    spent_cents: int
    count: int


class ByCategoryOut(Range):
    total_spent_cents: int
    items: list[CategoryTotalOut]


class TrendPoint(Range):
    spent_cents: int
    income_cents: int


class TrendOut(BaseModel):
    currency: Currency = "USD"
    items: list[TrendPoint]


class MerchantOut(BaseModel):
    merchant: str
    spent_cents: int
    count: int


class TopMerchantsOut(Range):
    items: list[MerchantOut]


class SubscriptionOut(BaseModel):
    currency: Currency = "USD"
    merchant: str
    description: str
    typical_amount_cents: int
    cadence_days: int
    last_seen_on: date
    next_expected_on: date
    count: int


class CurrenciesOut(BaseModel):
    """Which currencies the user has accounts in: one report per currency."""

    items: list[Currency]
