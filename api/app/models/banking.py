"""Bank data: accounts, imports, transactions, remembered CSV mappings (M3).

Money is always integer cents (`*_cents`, negative = money out): never a
float, because floats can't hold most decimal amounts exactly. The unique
constraint on (account_id, dedupe_hash) is what makes re-importing a
statement harmless: the database itself refuses a second copy (D-01).
"""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models import Base, TableMixin


def _user_fk() -> Mapped[uuid.UUID]:
    return mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)


def _account_fk() -> Mapped[uuid.UUID]:
    return mapped_column(Uuid, ForeignKey("accounts.id", ondelete="CASCADE"), index=True)


class Account(TableMixin, Base):
    __tablename__ = "accounts"
    __table_args__ = (
        CheckConstraint("type IN ('checking', 'savings', 'credit', 'cash')", name="type"),
        CheckConstraint("import_format IN ('csv', 'ofx')", name="import_format"),
        CheckConstraint("last4 ~ '^[0-9]{4}$'", name="last4"),
        CheckConstraint("currency IN ('USD', 'EUR', 'XOF')", name="currency"),
    )

    user_id: Mapped[uuid.UUID] = _user_fk()
    nickname: Mapped[str] = mapped_column(String(60))
    institution_name: Mapped[str | None] = mapped_column(String(80))
    type: Mapped[str] = mapped_column(String(10))
    # Only ever the last 4 digits; a full account number is never stored (SPEC 6.3).
    last4: Mapped[str | None] = mapped_column(String(4))
    # Set by the first confirmed import and never changed: CSV and OFX hash
    # the same transaction differently, so mixing them would duplicate rows (D-19).
    import_format: Mapped[str | None] = mapped_column(String(3))
    # ISO 4217 code (M12, D-86). Every amount on this account, its balance and
    # its transactions, is in this currency's minor unit. Locked once the
    # account has transactions: changing it would silently rescale them.
    currency: Mapped[str] = mapped_column(String(3), default="USD", server_default="USD")
    # The latest balance a statement printed, and its date (D-57). The
    # current balance = that + every transaction dated after it.
    statement_balance_cents: Mapped[int | None] = mapped_column(BigInteger)
    statement_balance_on: Mapped[date | None] = mapped_column(Date)
    current_balance_cents: Mapped[int] = mapped_column(BigInteger, default=0)


class Import(TableMixin, Base):
    """One uploaded statement. A preview row becomes 'confirmed' exactly once."""

    __tablename__ = "imports"
    __table_args__ = (
        CheckConstraint("file_type IN ('csv', 'ofx', 'qfx')", name="file_type"),
        CheckConstraint("status IN ('preview', 'confirmed')", name="status"),
    )

    user_id: Mapped[uuid.UUID] = _user_fk()
    account_id: Mapped[uuid.UUID] = _account_fk()
    filename: Mapped[str] = mapped_column(String(255))
    file_type: Mapped[str] = mapped_column(String(3))
    file_sha256: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(10), default="preview")
    row_count: Mapped[int] = mapped_column(Integer)
    imported_count: Mapped[int] = mapped_column(Integer, default=0)
    skipped_duplicate_count: Mapped[int] = mapped_column(Integer, default=0)
    # Parsed rows waiting for confirmation; emptied on confirm. The file
    # itself is never stored (SPEC 6.3), only these rows and its hash.
    pending_rows: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    # A balance printed on the statement, applied on confirm (D-57).
    statement_balance_cents: Mapped[int | None] = mapped_column(BigInteger)
    statement_balance_on: Mapped[date | None] = mapped_column(Date)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Transaction(TableMixin, Base):
    __tablename__ = "transactions"
    __table_args__ = (
        UniqueConstraint("account_id", "dedupe_hash", name="uq_transactions_account_dedupe"),
        Index("ix_transactions_user_posted", "user_id", "posted_on"),
        CheckConstraint("category_source IN ('rule', 'ai', 'user')", name="category_source"),
    )

    # No single-column index: ix_transactions_user_posted starts with user_id.
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"))
    account_id: Mapped[uuid.UUID] = _account_fk()
    import_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("imports.id", ondelete="SET NULL"), index=True
    )
    posted_on: Mapped[date] = mapped_column(Date)
    description_raw: Mapped[str] = mapped_column(String(500))
    amount_cents: Mapped[int] = mapped_column(BigInteger)
    # The bank's own transaction id (OFX FITID), kept for traceability (D-01).
    fitid: Mapped[str | None] = mapped_column(String(255))
    dedupe_hash: Mapped[str] = mapped_column(String(64))
    is_cash: Mapped[bool] = mapped_column(Boolean, default=False)
    # The receipt that backs this row (M6): a cash receipt, or a matched card one.
    receipt_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("receipts.id", ondelete="SET NULL"), unique=True
    )
    # NULL = Uncategorized. SET NULL: deleting a category un-categorizes rows.
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("categories.id", ondelete="SET NULL"), index=True
    )
    # Who decided: a rule (the user's or a built-in keyword), the AI, or the
    # user by hand. "user" is never overwritten automatically (M4, SPEC 7.2).
    category_source: Mapped[str | None] = mapped_column(String(10))
    # Read-only link to the account, loaded in the same query (a JOIN), so the
    # API can say which currency each row is in without one query per row (M12).
    account: Mapped[Account] = relationship(lazy="joined", viewonly=True)


class BankCsvMapping(TableMixin, Base):
    """How to read one bank's CSV layout, remembered after the first import."""

    __tablename__ = "bank_csv_mappings"
    __table_args__ = (
        UniqueConstraint("user_id", "header_signature", name="uq_bank_csv_mappings_user_header"),
    )

    user_id: Mapped[uuid.UUID] = _user_fk()
    # SHA-256 of the normalized header row: each bank's export has its own
    # headers, so this recognizes "the same bank's CSV" without asking (D-58).
    header_signature: Mapped[str] = mapped_column(String(64))
    institution_name: Mapped[str | None] = mapped_column(String(80))
    column_map: Mapped[dict[str, Any]] = mapped_column(JSONB)
    delimiter: Mapped[str] = mapped_column(String(1))
    date_format: Mapped[str] = mapped_column(String(20))
