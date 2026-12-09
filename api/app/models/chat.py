"""The `chat_messages` table (M7, SPEC 5, 7.5).

One row per message the user and the assistant exchanged. The server keeps
the last 50 per user (`services/chat.py`). `status` marks an assistant turn
whose numbers failed the grounding check: it stores no text, and the app
shows its own translated "I couldn't verify that number" instead.
"""

import uuid
from datetime import date

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    ForeignKey,
    Identity,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models import Base, TableMixin


class ChatMessage(TableMixin, Base):
    __tablename__ = "chat_messages"
    __table_args__ = (
        CheckConstraint("role IN ('user', 'assistant')", name="role"),
        CheckConstraint("status IN ('ok', 'unverified')", name="status"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    # Order of arrival. `created_at` can't order a question and its answer: both
    # are written in one transaction, and now() is the same inside a transaction.
    seq: Mapped[int] = mapped_column(BigInteger, Identity(), index=False)
    role: Mapped[str] = mapped_column(String(9))
    content: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), default="ok")


class ChatUsage(TableMixin, Base):
    """Questions asked per user per day: the daily limit (SPEC 11.3).

    Separate from `chat_messages` on purpose: history is capped at 50 messages
    and the user can clear it, and neither may reset or hide the day's count.
    """

    __tablename__ = "chat_usage"
    __table_args__ = (UniqueConstraint("user_id", "day"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    day: Mapped[date] = mapped_column(Date)
    questions: Mapped[int] = mapped_column(Integer, default=0)
