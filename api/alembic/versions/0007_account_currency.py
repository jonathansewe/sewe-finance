"""Account currency (M12).

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-15

Every existing account was in US dollars, so the server default fills them in.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "accounts",
        sa.Column("currency", sa.String(length=3), server_default="USD", nullable=False),
    )
    op.create_check_constraint(
        op.f("ck_accounts_currency"), "accounts", "currency IN ('USD', 'EUR', 'XOF')"
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_accounts_currency"), "accounts", type_="check")
    op.drop_column("accounts", "currency")
