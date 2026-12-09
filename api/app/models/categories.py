"""Categories and the rules that assign them (M4, SPEC 5, 7.2).

A built-in category has `user_id = NULL` and a `name_key` that the app
translates ("food" → "Food" / "Alimentation" / "Comida"). A custom one
("Mom") belongs to one user and stores the user's own text. "Uncategorized"
is not a row: it is `transactions.category_id IS NULL`.
"""

import uuid

from sqlalchemy import CheckConstraint, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models import Base, TableMixin


class Category(TableMixin, Base):
    __tablename__ = "categories"
    __table_args__ = (
        CheckConstraint("kind IN ('expense', 'income', 'transfer')", name="kind"),
        # Built-in rows have a key and no owner; custom rows the opposite.
        CheckConstraint(
            "(user_id IS NULL AND name_key IS NOT NULL AND custom_name IS NULL)"
            " OR (user_id IS NOT NULL AND name_key IS NULL AND custom_name IS NOT NULL)",
            name="builtin_or_custom",
        ),
    )

    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    name_key: Mapped[str | None] = mapped_column(String(40), unique=True)
    custom_name: Mapped[str | None] = mapped_column(String(40))
    kind: Mapped[str] = mapped_column(String(10))
    color: Mapped[str] = mapped_column(String(7))


class CategoryRule(TableMixin, Base):
    """'Description matches <pattern>' → category. Learned from corrections."""

    __tablename__ = "category_rules"
    __table_args__ = (
        CheckConstraint("match_type IN ('exact', 'contains', 'regex')", name="match_type"),
        CheckConstraint("created_from IN ('user', 'chat')", name="created_from"),
        CheckConstraint("char_length(pattern) BETWEEN 1 AND 200", name="pattern_length"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    match_type: Mapped[str] = mapped_column(String(10))
    pattern: Mapped[str] = mapped_column(String(200))
    category_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("categories.id", ondelete="CASCADE")
    )
    created_from: Mapped[str] = mapped_column(String(10), default="user")
