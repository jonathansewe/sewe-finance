"""The `receipts` table (M6, SPEC 5, 7.4).

A receipt starts as a *draft*: the photo is stored (in R2, by `object_key`)
and the AI's reading fills the fields. The user checks every field, then
confirms: a cash receipt becomes a cash transaction, a card receipt is
linked to the matching bank transaction. Drafts nobody confirms are
deleted after 7 days, photo included.
"""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import BigInteger, CheckConstraint, Date, DateTime, ForeignKey, String, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models import Base, TableMixin


class Receipt(TableMixin, Base):
    __tablename__ = "receipts"
    __table_args__ = (
        CheckConstraint("status IN ('draft', 'confirmed')", name="status"),
        CheckConstraint("payment_method IN ('cash', 'card', 'other')", name="payment_method"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    object_key: Mapped[str] = mapped_column(String(200))
    merchant: Mapped[str | None] = mapped_column(String(120))
    total_cents: Mapped[int | None] = mapped_column(BigInteger)
    purchased_on: Mapped[date | None] = mapped_column(Date)
    payment_method: Mapped[str | None] = mapped_column(String(5))
    line_items: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    # What the AI returned, kept to compare with what the user saved.
    raw_ai_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(10), default="draft")
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
