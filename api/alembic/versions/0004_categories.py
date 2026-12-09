"""Categories, category rules, and a category on every transaction (M4).

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-08

Generated with autogenerate, then edited: the CHECK on
transactions.category_source is added by hand (autogenerate doesn't
compare CHECK constraints), and the built-in categories are inserted as
literal rows. Migrations never import app code, so later edits to
app/services/builtin_categories.py can't change what this one did.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# (id, key, kind, color): fixed ids, uuid5 of the key (builtin_categories.py).
BUILTINS = [
    ("9a5db1be-57c8-5da5-97ac-656677a72774", "housing", "expense", "#8B5CF6"),
    ("c87348f7-7f68-5b76-a201-d8382940007b", "groceries", "expense", "#22C55E"),
    ("e41c063d-59e9-56a8-aea8-dd8d85f394e6", "food", "expense", "#F97316"),
    ("761a5e82-4b0d-514a-bc3b-823ec95ee928", "transport", "expense", "#0EA5E9"),
    ("7634dd4d-56fb-5987-a48b-268153240a64", "shopping", "expense", "#EC4899"),
    ("2049f959-f893-5ba0-a93d-f8a3dd0b6e4b", "entertainment", "expense", "#EAB308"),
    ("4cddc027-34bb-5e2b-aac9-1900ee601e0a", "subscriptions", "expense", "#6366F1"),
    ("9f49fd1d-a739-5d34-8621-4bae8fe2fc1f", "utilities", "expense", "#14B8A6"),
    ("27b602a1-c195-5747-8859-452e77beafbb", "health", "expense", "#EF4444"),
    ("5a3254a5-1206-56a9-b215-789a619a0d05", "travel", "expense", "#06B6D4"),
    ("047e733d-02ee-5681-ae53-c395de5c2b0a", "education", "expense", "#A855F7"),
    ("49e5fbce-df5d-5e9a-b626-26e1c18569b3", "fees", "expense", "#64748B"),
    ("9d354ca0-4f8c-5015-9006-4460daf72bdd", "income", "income", "#16A34A"),
    ("dbc21bd8-0d69-5a63-b8a8-fa9fba64ca32", "transfer", "transfer", "#94A3B8"),
]


def upgrade() -> None:
    op.create_table(
        "categories",
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("name_key", sa.String(length=40), nullable=True),
        sa.Column("custom_name", sa.String(length=40), nullable=True),
        sa.Column("kind", sa.String(length=10), nullable=False),
        sa.Column("color", sa.String(length=7), nullable=False),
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
            "kind IN ('expense', 'income', 'transfer')", name=op.f("ck_categories_kind")
        ),
        sa.CheckConstraint(
            "(user_id IS NULL AND name_key IS NOT NULL AND custom_name IS NULL)"
            " OR (user_id IS NOT NULL AND name_key IS NULL AND custom_name IS NOT NULL)",
            name=op.f("ck_categories_builtin_or_custom"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_categories_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_categories")),
        sa.UniqueConstraint("name_key", name=op.f("uq_categories_name_key")),
    )
    op.create_index(op.f("ix_categories_user_id"), "categories", ["user_id"], unique=False)
    op.create_table(
        "category_rules",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("match_type", sa.String(length=10), nullable=False),
        sa.Column("pattern", sa.String(length=200), nullable=False),
        sa.Column("category_id", sa.Uuid(), nullable=False),
        sa.Column("created_from", sa.String(length=10), nullable=False),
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
            "created_from IN ('user', 'chat')", name=op.f("ck_category_rules_created_from")
        ),
        sa.CheckConstraint(
            "match_type IN ('exact', 'contains', 'regex')",
            name=op.f("ck_category_rules_match_type"),
        ),
        sa.CheckConstraint(
            "char_length(pattern) BETWEEN 1 AND 200", name=op.f("ck_category_rules_pattern_length")
        ),
        sa.ForeignKeyConstraint(
            ["category_id"],
            ["categories.id"],
            name=op.f("fk_category_rules_category_id_categories"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_category_rules_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_category_rules")),
    )
    op.create_index(op.f("ix_category_rules_user_id"), "category_rules", ["user_id"], unique=False)
    op.add_column("transactions", sa.Column("category_id", sa.Uuid(), nullable=True))
    op.add_column("transactions", sa.Column("category_source", sa.String(length=10), nullable=True))
    op.create_index(
        op.f("ix_transactions_category_id"), "transactions", ["category_id"], unique=False
    )
    op.create_foreign_key(
        op.f("fk_transactions_category_id_categories"),
        "transactions",
        "categories",
        ["category_id"],
        ["id"],
        ondelete="SET NULL",
    )

    op.create_check_constraint(
        "category_source", "transactions", "category_source IN ('rule', 'ai', 'user')"
    )
    builtins = sa.table(
        "categories",
        sa.column("id", sa.Uuid()),
        sa.column("name_key", sa.String()),
        sa.column("kind", sa.String()),
        sa.column("color", sa.String()),
    )
    op.bulk_insert(
        builtins,
        [
            {"id": uid, "name_key": key, "kind": kind, "color": color}
            for uid, key, kind, color in BUILTINS
        ],
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_transactions_category_source"), "transactions", type_="check")
    op.drop_constraint(
        op.f("fk_transactions_category_id_categories"), "transactions", type_="foreignkey"
    )
    op.drop_index(op.f("ix_transactions_category_id"), table_name="transactions")
    op.drop_column("transactions", "category_source")
    op.drop_column("transactions", "category_id")
    op.drop_index(op.f("ix_category_rules_user_id"), table_name="category_rules")
    op.drop_table("category_rules")
    op.drop_index(op.f("ix_categories_user_id"), table_name="categories")
    op.drop_table("categories")
