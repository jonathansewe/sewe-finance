"""Bodies for /receipts and POST /transactions/cash (M6, SPEC 7.4, 8)."""

import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.banking import TransactionOut


class ReceiptOut(BaseModel):
    id: uuid.UUID
    status: Literal["draft", "confirmed"]
    merchant: str | None
    total_cents: int | None  # positive: what was paid
    purchased_on: date | None
    payment_method: Literal["cash", "card", "other"] | None
    line_items: list[dict[str, str]]
    read_by_ai: bool  # False: the AI couldn't read it (or no key); fill in by hand
    candidates: list[TransactionOut]  # card rows it could be, best first


class ReceiptPatch(BaseModel):
    merchant: str | None = Field(default=None, min_length=1, max_length=120)
    total_cents: int | None = Field(default=None, gt=0, lt=100_000_000)
    purchased_on: date | None = None
    payment_method: Literal["cash", "card", "other"] | None = None


class ReceiptConfirm(BaseModel):
    mode: Literal["cash", "match", "keep"]
    transaction_id: uuid.UUID | None = None  # for "match"
    category_id: uuid.UUID | None = None  # for "cash"; None = let the rules decide


class ConfirmResult(BaseModel):
    receipt: ReceiptOut
    transaction: TransactionOut | None


class CashIn(BaseModel):
    description: str = Field(min_length=1, max_length=120)
    amount_cents: int = Field(gt=0, lt=100_000_000)  # what was spent, positive
    posted_on: date
    category_id: uuid.UUID | None = None
