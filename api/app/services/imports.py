"""Statement import in two steps: preview, then confirm (SPEC 7.1).

Preview parses the file, computes every row's dedupe hash, marks which ones
the account already has, and parks the parsed rows on an `imports` row. The
file itself is dropped right away (SPEC 6.3). Confirm then inserts the rows
with ON CONFLICT DO NOTHING, so the database, not this code, guarantees
that a re-import adds nothing (D-01). Both steps enforce the account's
format lock (D-19), and confirm runs at most once per preview (D-41 style).
"""

import hashlib
import uuid
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app import clock
from app.errors import ApiError
from app.models import Account, BankCsvMapping, Import, Transaction, User
from app.schemas.banking import MappingRequiredOut, PreviewOut, PreviewRow
from app.services.categorizer import apply_rules, builtin_rule_specs, categorize, user_rule_specs
from app.services.dedupe import DedupeInput, compute_dedupe_hashes
from app.services.parsers import StatementError, decode_text, detect_file_type
from app.services.parsers.csv_parser import (
    DATE_FORMATS,
    CsvMapping,
    header_signature,
    parse_csv,
    read_table,
    suggest_mapping,
)
from app.services.parsers.ofx_parser import parse_ofx

MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # SPEC 7.1
PREVIEW_ROWS = 20
SAMPLE_ROWS = 5
STALE_PREVIEW = timedelta(hours=24)


@dataclass
class _Parsed:
    file_type: str
    rows: list[dict[str, Any]]
    last4: str | None
    balance_cents: int | None
    balance_on: date | None


def _format_of(file_type: str) -> str:
    return "csv" if file_type == "csv" else "ofx"  # QFX is OFX


def _format_locked(account: Account) -> ApiError:
    return ApiError(
        409,
        "account_format_locked",
        f"This account takes {account.import_format} files only; use a separate account",
        details={"format": (account.import_format or "").upper()},
    )


def get_account(db: Session, user: User, account_id: uuid.UUID) -> Account:
    account = db.scalar(select(Account).where(Account.id == account_id, Account.user_id == user.id))
    if account is None:  # same answer for "not yours" and "doesn't exist"
        raise ApiError(404, "account_not_found", "No such account")
    return account


def preview(
    db: Session,
    user: User,
    account: Account,
    filename: str,
    data: bytes,
    mapping_json: dict[str, Any] | None,
) -> PreviewOut | MappingRequiredOut:
    try:
        file_type = detect_file_type(filename, data)
    except StatementError as exc:
        raise _bad_file(exc, 415 if exc.code == "file_type_unsupported" else 422) from None
    if account.import_format and account.import_format != _format_of(file_type):
        raise _format_locked(account)
    try:
        parsed = _parse(db, user, account, file_type, data, mapping_json)
    except StatementError as exc:
        raise _bad_file(exc, 422) from None
    if isinstance(parsed, MappingRequiredOut):
        return parsed

    existing = set(
        db.scalars(
            select(Transaction.dedupe_hash).where(
                Transaction.account_id == account.id,
                Transaction.dedupe_hash.in_([r["dedupe_hash"] for r in parsed.rows]),
            )
        )
    )
    file_sha256 = hashlib.sha256(data).hexdigest()
    already = db.scalar(
        select(func.max(Import.confirmed_at)).where(
            Import.user_id == user.id,
            Import.file_sha256 == file_sha256,
            Import.status == "confirmed",
        )
    )
    # Previews nobody confirmed within a day are dropped (they hold rows).
    db.execute(
        delete(Import).where(
            Import.user_id == user.id,
            Import.status == "preview",
            Import.created_at < clock.utcnow() - STALE_PREVIEW,
        )
    )
    record = Import(
        user_id=user.id,
        account_id=account.id,
        filename=filename[:255],
        file_type=parsed.file_type,
        file_sha256=file_sha256,
        status="preview",
        row_count=len(parsed.rows),
        imported_count=0,
        skipped_duplicate_count=0,
        pending_rows=parsed.rows,
        statement_balance_cents=parsed.balance_cents,
        statement_balance_on=parsed.balance_on,
    )
    db.add(record)
    db.commit()
    duplicates = sum(1 for r in parsed.rows if r["dedupe_hash"] in existing)
    user_rules, builtins = user_rule_specs(db, user), builtin_rule_specs()
    return PreviewOut(
        import_id=record.id,
        file_type=parsed.file_type,  # type: ignore[arg-type]
        row_count=len(parsed.rows),
        new_count=len(parsed.rows) - duplicates,
        duplicate_count=duplicates,
        already_imported_on=already,
        detected_last4=parsed.last4,
        rows=[
            PreviewRow(
                posted_on=date.fromisoformat(r["posted_on"]),
                description=r["description"],
                amount_cents=r["amount_cents"],
                is_duplicate=r["dedupe_hash"] in existing,
                # Rules only: the AI runs after confirm, not on every preview.
                category_id=categorize(r["description"], user_rules, builtins),
            )
            for r in parsed.rows[:PREVIEW_ROWS]
        ],
    )


def _bad_file(exc: StatementError, status: int) -> ApiError:
    details: dict[str, int | str] | None = {"row": exc.row} if exc.row is not None else None
    return ApiError(status, exc.code, exc.message, details=details)


def _parse(
    db: Session,
    user: User,
    account: Account,
    file_type: str,
    data: bytes,
    mapping_json: dict[str, Any] | None,
) -> _Parsed | MappingRequiredOut:
    if file_type == "csv":
        table = read_table(decode_text(data))
        signature = header_signature(table.header)
        remembered = db.scalar(
            select(BankCsvMapping).where(
                BankCsvMapping.user_id == user.id, BankCsvMapping.header_signature == signature
            )
        )
        if mapping_json is not None:
            mapping = CsvMapping.from_json(mapping_json, len(table.header))
        elif remembered is not None:
            mapping = CsvMapping.from_json(remembered.column_map, len(table.header))
        else:
            suggested, sure = suggest_mapping(table)
            if suggested is None or not sure:
                return MappingRequiredOut(
                    columns=table.header,
                    sample=table.rows[:SAMPLE_ROWS],
                    suggested=suggested.to_json() if suggested else None,
                    date_formats=DATE_FORMATS,
                )
            mapping = suggested
        statement = parse_csv(table, mapping, account.currency)
        if mapping_json is not None:  # the user's answer: remember it (D-58)
            _remember_mapping(db, user, account, signature, table.delimiter, mapping)
    else:
        statement = parse_ofx(data, account.currency)
    hashes = compute_dedupe_hashes(
        [DedupeInput(r.posted_on, r.amount_cents, r.description, r.fitid) for r in statement.rows],
        account.id,
    )
    rows = [
        {
            "posted_on": r.posted_on.isoformat(),
            "description": r.description,
            "amount_cents": r.amount_cents,
            "fitid": r.fitid,
            "dedupe_hash": h,
        }
        for r, h in zip(statement.rows, hashes, strict=True)
    ]
    return _Parsed(file_type, rows, statement.last4, statement.balance_cents, statement.balance_on)


def _remember_mapping(
    db: Session, user: User, account: Account, signature: str, delimiter: str, mapping: CsvMapping
) -> None:
    stmt = insert(BankCsvMapping).values(
        id=uuid.uuid4(),
        user_id=user.id,
        header_signature=signature,
        institution_name=account.institution_name,
        column_map=mapping.to_json(),
        delimiter=delimiter,
        date_format=mapping.date_format,
    )
    db.execute(
        stmt.on_conflict_do_update(
            constraint="uq_bank_csv_mappings_user_header",
            set_={"column_map": stmt.excluded.column_map, "date_format": stmt.excluded.date_format},
        )
    )


def confirm(
    db: Session, user: User, import_id: uuid.UUID
) -> tuple[Import, Account, list[uuid.UUID]]:
    """Returns the import, its account, and the new rows that no rule matched."""
    record = db.scalar(select(Import).where(Import.id == import_id, Import.user_id == user.id))
    if record is None:
        raise ApiError(404, "import_not_found", "No such import")
    # Claim the preview atomically: two confirms racing can't both win.
    claimed = db.execute(
        update(Import)
        .where(Import.id == record.id, Import.status == "preview")
        .values(status="confirmed", confirmed_at=clock.utcnow())
        .returning(Import.id)
    ).first()
    if claimed is None:
        db.rollback()
        raise ApiError(409, "import_already_confirmed", "This import was already confirmed")
    account = get_account(db, user, record.account_id)
    fmt = _format_of(record.file_type)
    # Set the lock in the same statement that checks it, so two previews in
    # different formats can't both be confirmed (D-19).
    locked = db.execute(
        update(Account)
        .where(
            Account.id == account.id,
            (Account.import_format.is_(None)) | (Account.import_format == fmt),
        )
        .values(import_format=fmt)
        .returning(Account.id)
    ).first()
    if locked is None:
        db.rollback()
        db.refresh(account)
        raise _format_locked(account)

    rows = record.pending_rows or []
    new_ids: list[uuid.UUID] = []
    if rows:
        result = db.execute(
            insert(Transaction)
            .values(
                [
                    {
                        "id": uuid.uuid4(),
                        "user_id": user.id,
                        "account_id": account.id,
                        "import_id": record.id,
                        "posted_on": date.fromisoformat(r["posted_on"]),
                        "description_raw": r["description"],
                        "amount_cents": r["amount_cents"],
                        "fitid": r["fitid"],
                        "dedupe_hash": r["dedupe_hash"],
                        "is_cash": False,
                    }
                    for r in rows
                ]
            )
            .on_conflict_do_nothing(constraint="uq_transactions_account_dedupe")
            .returning(Transaction.id)
        )
        new_ids = [row[0] for row in result.all()]
    inserted = len(new_ids)
    db.refresh(account)
    if record.statement_balance_on is not None and (
        account.statement_balance_on is None
        or record.statement_balance_on >= account.statement_balance_on
    ):
        account.statement_balance_cents = record.statement_balance_cents
        account.statement_balance_on = record.statement_balance_on
    recompute_balance(db, account)
    # Rules run now (local and fast); what's left goes to the AI later.
    new_rows = list(db.scalars(select(Transaction).where(Transaction.id.in_(new_ids))))
    apply_rules(db, user, new_rows)
    left_for_ai = [tx.id for tx in new_rows if tx.category_id is None]
    record.imported_count = inserted
    record.skipped_duplicate_count = len(rows) - inserted
    record.pending_rows = None
    db.commit()
    return record, account, left_for_ai


def recompute_balance(db: Session, account: Account) -> None:
    """Statement balance (if any) + every transaction dated after it (D-57)."""
    query = select(func.coalesce(func.sum(Transaction.amount_cents), 0)).where(
        Transaction.account_id == account.id
    )
    if account.statement_balance_on is not None:
        query = query.where(Transaction.posted_on > account.statement_balance_on)
    after: int = db.scalar(query) or 0
    account.current_balance_cents = (account.statement_balance_cents or 0) + after
