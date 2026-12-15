"""Request and response bodies for accounts, imports and transactions (M3).

Money crosses the API as integer cents (`*_cents`), never as a decimal
string or float; the app formats it for display. Dates are ISO
`YYYY-MM-DD`.
"""

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.services.currency import Currency

AccountType = Literal["checking", "savings", "credit", "cash"]


class AccountIn(BaseModel):
    nickname: str = Field(min_length=1, max_length=60)
    institution_name: str | None = Field(default=None, max_length=80)
    type: AccountType
    last4: str | None = Field(default=None, pattern=r"^\d{4}$")
    currency: Currency = "USD"


class AccountPatch(BaseModel):
    nickname: str | None = Field(default=None, min_length=1, max_length=60)
    institution_name: str | None = Field(default=None, max_length=80)
    type: AccountType | None = None
    last4: str | None = Field(default=None, pattern=r"^\d{4}$")
    # Only while the account has no transactions (409 account_currency_locked).
    currency: Currency | None = None


class AccountOut(BaseModel):
    id: uuid.UUID
    nickname: str
    institution_name: str | None
    type: AccountType
    last4: str | None
    import_format: Literal["csv", "ofx"] | None
    currency: Currency
    # In the currency's minor unit: cents for USD/EUR, francs for XOF (M12).
    current_balance_cents: int
    # "statement": anchored on a balance the bank printed; "transactions":
    # just the sum of imported rows, because no statement showed a balance.
    balance_source: Literal["statement", "transactions"]
    balance_as_of: date | None
    transaction_count: int


class PreviewRow(BaseModel):
    posted_on: date
    description: str
    amount_cents: int
    is_duplicate: bool
    category_id: uuid.UUID | None = None  # from rules; the AI runs after confirm


class PreviewOut(BaseModel):
    status: Literal["ready"] = "ready"
    import_id: uuid.UUID
    file_type: Literal["csv", "ofx", "qfx"]
    row_count: int
    new_count: int
    duplicate_count: int
    # Set when this exact file was already imported (warning only).
    already_imported_on: datetime | None
    detected_last4: str | None
    rows: list[PreviewRow]  # the first 20, in file order


class MappingRequiredOut(BaseModel):
    """The CSV layout is new and ambiguous: the app must ask the user."""

    status: Literal["mapping_required"] = "mapping_required"
    columns: list[str]
    sample: list[list[str]]  # first rows, as text, to help the user choose
    suggested: dict[str, Any] | None
    date_formats: list[str]


class ConfirmOut(BaseModel):
    import_id: uuid.UUID
    imported: int
    skipped_duplicates: int
    account: AccountOut


class ImportOut(BaseModel):
    id: uuid.UUID
    account_id: uuid.UUID
    filename: str
    file_type: Literal["csv", "ofx", "qfx"]
    status: Literal["preview", "confirmed"]
    row_count: int
    imported_count: int
    skipped_duplicate_count: int
    created_at: datetime


CategorySource = Literal["rule", "ai", "user"]


class TransactionOut(BaseModel):
    id: uuid.UUID
    account_id: uuid.UUID
    posted_on: date
    description: str
    amount_cents: int  # minor units of `currency` (M12)
    currency: Currency
    is_cash: bool
    category_id: uuid.UUID | None = None  # None = Uncategorized
    category_source: CategorySource | None = None


class TransactionPage(BaseModel):
    items: list[TransactionOut]
    page: int
    has_more: bool
