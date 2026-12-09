"""Receipts, and a receipt link on transactions (M6).

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-09

Generated with autogenerate, then reviewed. transactions.receipt_id is
unique: one receipt backs at most one transaction.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "receipts",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("object_key", sa.String(length=200), nullable=False),
        sa.Column("merchant", sa.String(length=120), nullable=True),
        sa.Column("total_cents", sa.BigInteger(), nullable=True),
        sa.Column("purchased_on", sa.Date(), nullable=True),
        sa.Column("payment_method", sa.String(length=5), nullable=True),
        sa.Column("line_items", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("raw_ai_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "payment_method IN ('cash', 'card', 'other')", name=op.f("ck_receipts_payment_method")
        ),
        sa.CheckConstraint("status IN ('draft', 'confirmed')", name=op.f("ck_receipts_status")),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_receipts_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_receipts")),
    )
    op.create_index(op.f("ix_receipts_user_id"), "receipts", ["user_id"], unique=False)
    op.add_column("transactions", sa.Column("receipt_id", sa.Uuid(), nullable=True))
    op.create_unique_constraint(op.f("uq_transactions_receipt_id"), "transactions", ["receipt_id"])
    op.create_foreign_key(
        op.f("fk_transactions_receipt_id_receipts"),
        "transactions",
        "receipts",
        ["receipt_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("fk_transactions_receipt_id_receipts"), "transactions", type_="foreignkey"
    )
    op.drop_constraint(op.f("uq_transactions_receipt_id"), "transactions", type_="unique")
    op.drop_column("transactions", "receipt_id")
    op.drop_index(op.f("ix_receipts_user_id"), table_name="receipts")
    op.drop_table("receipts")
