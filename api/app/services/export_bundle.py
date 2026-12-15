"""Export everything the user owns as one zip (SPEC 7.6, M8).

`build_export_bundle` is the M8 exercise, and it is PURE: it takes plain
dicts and returns zip bytes, so it can be tested without a database.
`load_user_data` is the database side. Two rules hold in both:
  - **Only this user's rows.** The loader filters by user, and the builder
    filters again, so a bug in one can't leak another user's data.
  - **Only listed fields.** Each table has an allowlist; password hashes,
    TOTP secrets, tokens, storage keys and raw AI output never appear.
Amounts stay integer cents (`amount_cents`); the CSV also uses cents, so a
spreadsheet never rounds them.
"""

import csv
import io
import json
import zipfile
from collections.abc import Mapping, Sequence
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Account,
    Category,
    CategoryRule,
    ChatMessage,
    Receipt,
    Transaction,
    User,
    UserSettings,
)
from app.services.report_text import category_name

# Which fields each table may export. Anything not listed is dropped.
FIELDS: dict[str, tuple[str, ...]] = {
    "accounts": (
        "id",
        "nickname",
        "institution_name",
        "type",
        "last4",
        "currency",  # M12: every amount of the account is in this currency
        "current_balance_cents",
        "import_format",
    ),
    "transactions": (
        "id",
        "account_id",
        "posted_on",
        "description",
        "amount_cents",
        "category_id",
        "category_source",
        "is_cash",
        "receipt_id",
    ),
    "categories": ("id", "name", "kind", "builtin"),
    "category_rules": ("id", "match_type", "pattern", "category_id", "created_from"),
    "receipts": (
        "id",
        "merchant",
        "total_cents",
        "purchased_on",
        "payment_method",
        "status",
        "line_items",
    ),
    "chat_messages": ("id", "role", "content", "status", "created_at"),
}
CSV_COLUMNS = ("posted_on", "description", "amount_cents", "category", "account", "is_cash")


def _mine(user_data: Mapping[str, Any], table: str) -> list[dict[str, Any]]:
    """This user's rows of `table`, reduced to the allowed fields."""
    owner = user_data["user_id"]
    return [
        {field: row.get(field) for field in FIELDS[table]}
        for row in user_data.get(table, [])
        if row.get("user_id") == owner
    ]


def _safe_cell(text: str) -> str:
    """A leading = + - @ (or tab/CR) would run as a formula in Excel (D-69)."""
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def build_export_bundle(user_data: Mapping[str, Any]) -> bytes:
    """`user_data` → zip bytes with `data.json` and `transactions.csv`."""
    tables = {table: _mine(user_data, table) for table in FIELDS}
    settings = user_data.get("settings") or {}
    document = {
        "exported_at": user_data.get("exported_at", ""),
        "settings": {k: settings.get(k) for k in ("theme", "language", "currency")},
        **tables,
    }
    categories = {c["id"]: c["name"] for c in tables["categories"]}
    accounts = {a["id"]: a["nickname"] for a in tables["accounts"]}

    csv_out = io.StringIO()
    writer = csv.writer(csv_out)
    writer.writerow(CSV_COLUMNS)
    for tx in tables["transactions"]:
        writer.writerow(
            [
                tx["posted_on"],
                _safe_cell(str(tx["description"] or "")),
                tx["amount_cents"],
                _safe_cell(categories.get(tx["category_id"], "")),
                _safe_cell(accounts.get(tx["account_id"], "")),
                "true" if tx["is_cash"] else "false",
            ]
        )

    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as bundle:
        bundle.writestr(
            "data.json", json.dumps(document, indent=2, ensure_ascii=False, default=str)
        )
        # UTF-8 with a BOM, so Excel shows accents correctly.
        bundle.writestr("transactions.csv", "﻿" + csv_out.getvalue())
    return out.getvalue()


def _rows(db: Session, model: type[Any], user: User) -> Sequence[Any]:
    return list(db.scalars(select(model).where(model.user_id == user.id)))


def load_user_data(db: Session, user: User, exported_at: str) -> dict[str, Any]:
    """Everything `build_export_bundle` needs, read for this user only."""
    uid = user.id

    def plain(row: Any, **extra: Any) -> dict[str, Any]:
        data = {c.key: getattr(row, c.key) for c in row.__mapper__.column_attrs}
        data["user_id"] = uid  # every row here was selected by this user's id
        return {**data, **extra}

    settings = db.scalar(select(UserSettings).where(UserSettings.user_id == uid))
    categories = db.scalars(
        select(Category).where((Category.user_id.is_(None)) | (Category.user_id == uid))
    )
    language = settings.language if settings else "en"
    return {
        "user_id": uid,
        "exported_at": exported_at,
        "settings": {
            "theme": settings.theme if settings else "system",
            "language": language,
            "currency": settings.currency if settings else "USD",
        },
        "accounts": [plain(a) for a in _rows(db, Account, user)],
        "transactions": [
            plain(t, description=t.description_raw, posted_on=t.posted_on.isoformat())
            for t in _rows(db, Transaction, user)
        ],
        "categories": [
            # Built-ins belong to no user; the export lists them so ids in the
            # transactions make sense. They are marked builtin, with their name.
            plain(
                c,
                user_id=uid,
                name=category_name(c.name_key, c.custom_name, language),
                builtin=c.user_id is None,
            )
            for c in categories
        ],
        "category_rules": [plain(r) for r in _rows(db, CategoryRule, user)],
        "receipts": [
            plain(r, purchased_on=r.purchased_on.isoformat() if r.purchased_on else None)
            for r in _rows(db, Receipt, user)
        ],
        "chat_messages": [
            plain(m, created_at=m.created_at.isoformat()) for m in _rows(db, ChatMessage, user)
        ],
    }
