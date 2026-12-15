"""Read a bank's CSV export: find the columns, then turn rows into cents.

Every bank lays its CSV out differently, so this happens in two steps.
`suggest_mapping` looks at headers AND cell contents to guess which column
is the date, description and amount (or debit + credit), and says whether
it is sure. If not, the app asks the user, and the answer is remembered
per header layout (D-58). `parse_csv` then applies a mapping strictly: one
unreadable cell stops the import with its row number, because a silently
skipped row would make the totals wrong.
"""

import csv
import hashlib
import io
import re
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import date, datetime
from typing import Any

from app.services.money import AmountError, parse_amount_cents
from app.services.parsers import ParsedRow, ParsedStatement, StatementError, clean_description

DATE_FORMATS = [
    "%Y-%m-%d",
    "%m/%d/%Y",
    "%m/%d/%y",
    "%d/%m/%Y",
    "%d/%m/%y",
    "%Y/%m/%d",
    "%m-%d-%Y",
    "%d-%m-%Y",
    "%d.%m.%Y",
    "%Y%m%d",
]

_KEYWORDS = {
    "date": ("date", "posted", "fecha", "datum"),
    "post": ("post", "posted", "booking", "valeur", "valor"),
    "description": (
        "description", "memo", "payee", "details", "detail", "name", "merchant",
        "narrative", "libell", "concepto", "descrip", "transaction",
    ),
    "amount": ("amount", "montant", "importe", "monto", "value"),
    "debit": ("debit", "withdrawal", "money out", "paid out", "charge", "débit", "cargo"),
    "credit": ("credit", "deposit", "money in", "paid in", "crédit", "abono", "payment"),
    "balance": ("balance", "solde", "saldo", "running"),
}  # fmt: skip

MAX_COLUMNS = 40


@dataclass
class CsvMapping:
    date_column: int
    description_column: int
    date_format: str
    amount_column: int | None = None
    debit_column: int | None = None
    credit_column: int | None = None
    balance_column: int | None = None
    # Some card exports print purchases as positive numbers; flip them.
    negate: bool = False

    def to_json(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_json(cls, data: dict[str, Any], columns: int) -> "CsvMapping":
        try:
            mapping = cls(**data)
        except TypeError as exc:
            raise StatementError("csv_mapping_invalid", "Unknown mapping fields") from exc
        mapping.validate(columns)
        return mapping

    def validate(self, columns: int) -> None:
        used = [self.date_column, self.description_column]
        if self.amount_column is not None:
            used.append(self.amount_column)
        elif self.debit_column is not None and self.credit_column is not None:
            used += [self.debit_column, self.credit_column]
        else:
            raise StatementError(
                "csv_mapping_invalid", "Pick an amount column, or both debit and credit"
            )
        if self.balance_column is not None:
            used.append(self.balance_column)
        if any(not 0 <= c < columns for c in used) or len(set(used)) != len(used):
            raise StatementError("csv_mapping_invalid", "Each field needs its own existing column")
        if self.date_format not in DATE_FORMATS:
            raise StatementError("csv_mapping_invalid", "Unknown date format")


@dataclass
class CsvTable:
    delimiter: str
    header: list[str]
    rows: list[list[str]]
    first_row_number: int  # 1-based line number of rows[0], for error messages
    has_header: bool


def header_signature(header: list[str]) -> str:
    normalized = "|".join(h.strip().casefold() for h in header)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def read_table(text: str) -> CsvTable:
    """Split the text into a header and rows, skipping any preamble lines."""
    sample = text[:8192]
    try:
        delimiter = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        delimiter = ","
    lines = [row for row in csv.reader(io.StringIO(text), delimiter=delimiter)]
    numbered = [(i + 1, [c.strip() for c in row]) for i, row in enumerate(lines)]
    numbered = [(n, row) for n, row in numbered if any(row)]
    if not numbered:
        raise StatementError("csv_empty", "The file has no rows")
    # The real table's width is the most common row width; anything before
    # the first row of that width is a preamble (account name, period...).
    width = Counter(len(row) for _, row in numbered).most_common(1)[0][0]
    if width < 2:
        raise StatementError("csv_unreadable", "Couldn't find columns in this file")
    if width > MAX_COLUMNS:
        raise StatementError("csv_unreadable", "Too many columns for a bank statement")
    start = next(i for i, (_, row) in enumerate(numbered) if len(row) == width)
    table = [(n, (row + [""] * width)[:width]) for n, row in numbered[start:]]
    first_line, first = table[0]
    # No header if the first row already holds a date and an amount.
    looks_like_data = any(_date_formats_for([c]) for c in first) and any(
        _is_amount(c) for c in first
    )
    if looks_like_data:
        header = [f"Column {i + 1}" for i in range(width)]
        return CsvTable(delimiter, header, [r for _, r in table], first_line, has_header=False)
    if len(table) < 2:
        raise StatementError("csv_empty", "The file has a header but no transactions")
    return CsvTable(delimiter, first, [r for _, r in table[1:]], table[1][0], has_header=True)


def _is_amount(cell: str) -> bool:
    try:
        parse_amount_cents(cell)
    except AmountError:
        return False
    return True


# A clearly named column ("Amount", "Date") counts even with a few bad
# cells, so parse_csv can name the broken row instead of us asking the
# user to pick columns, which wouldn't fix anything (D-60).
_NAMED_COLUMN_SHARE = 0.8


def _reads(cell: str, fmt: str) -> bool:
    try:
        datetime.strptime(cell, fmt)  # noqa: DTZ007 (dates, not times)
    except ValueError:
        return False
    return True


def _date_formats_for(values: list[str], name: str = "") -> list[str]:
    """Formats that read ALL non-empty values (most of them, for a "Date" column)."""
    cells = [v for v in values if v]
    if not cells:
        return []
    need = len(cells)
    if name and _has(name, "date"):
        need = max(1, int(len(cells) * _NAMED_COLUMN_SHARE))
    return [fmt for fmt in DATE_FORMATS if sum(_reads(c, fmt) for c in cells) >= need]


def _mostly_amounts(column: tuple[str, ...], name: str) -> bool:
    cells = [c for c in column if c]
    if not cells:
        return False
    readable = sum(_is_amount(c) for c in cells)
    named = any(_has(name, kind) for kind in ("amount", "debit", "credit", "balance"))
    return readable == len(cells) or (named and readable >= len(cells) * _NAMED_COLUMN_SHARE)


def _has(name: str, kind: str) -> bool:
    lower = name.casefold()
    return any(word in lower for word in _KEYWORDS[kind])


def suggest_mapping(table: CsvTable) -> tuple[CsvMapping | None, bool]:
    """Best guess at the columns, and whether we're sure enough to skip asking."""
    columns = list(zip(*table.rows, strict=True)) if table.rows else []
    header = table.header
    date_cols = {i: _date_formats_for(list(col), header[i]) for i, col in enumerate(columns)}
    date_cols = {i: fmts for i, fmts in date_cols.items() if fmts}
    amount_cols = [
        i for i, col in enumerate(columns) if i not in date_cols and _mostly_amounts(col, header[i])
    ]
    text_cols = [
        i
        for i, col in enumerate(columns)
        if i not in date_cols
        and i not in amount_cols
        and any(re.search(r"[A-Za-z]", c) for c in col)
    ]
    if not date_cols or not text_cols or not amount_cols:
        return None, False

    sure = True
    # Date: prefer the posting date when a file has both (Chase: Transaction/Post Date).
    posted = [i for i in date_cols if _has(header[i], "post")]
    date_column = posted[0] if posted else min(date_cols)
    if len(date_cols) > 1 and not posted:
        sure = False
    formats = date_cols[date_column]
    if (
        "%m/%d/%Y" in formats
        and "%d/%m/%Y" in formats
        or ("%m/%d/%y" in formats and "%d/%m/%y" in formats)
    ):
        sure = False  # every day is ≤ 12: can't tell 03/04 apart
    date_format = formats[0]

    described = [i for i in text_cols if _has(header[i], "description")]
    if described:
        description_column = described[0]
    else:
        description_column = max(text_cols, key=lambda i: sum(len(c) for c in columns[i]))
        sure = sure and len(text_cols) == 1

    balance = [i for i in amount_cols if _has(header[i], "balance")]
    balance_column = balance[0] if balance else None
    money = [i for i in amount_cols if i != balance_column]
    debit = [i for i in money if _has(header[i], "debit")]
    credit = [i for i in money if _has(header[i], "credit")]
    mapping = CsvMapping(
        date_column=date_column,
        description_column=description_column,
        date_format=date_format,
        balance_column=balance_column,
    )
    if debit and credit and debit[0] != credit[0]:
        mapping.debit_column, mapping.credit_column = debit[0], credit[0]
    else:
        named = [i for i in money if _has(header[i], "amount")]
        if named:
            mapping.amount_column = named[0]
        elif len(money) == 1:
            mapping.amount_column = money[0]
        elif money:
            mapping.amount_column, sure = money[0], False
        else:
            return None, False
    if not table.has_header:
        sure = sure and len(money) == 1
    return mapping, sure


def parse_csv(table: CsvTable, mapping: CsvMapping, currency: str = "USD") -> ParsedStatement:
    """Read every row; amounts are read in the account's currency (M12)."""
    mapping.validate(len(table.header))
    statement = ParsedStatement()
    last_balance: tuple[date, int] | None = None
    for offset, row in enumerate(table.rows):
        line = table.first_row_number + offset
        date_cell = row[mapping.date_column]
        money_columns = (
            [mapping.amount_column]
            if mapping.amount_column is not None
            else [mapping.debit_column, mapping.credit_column]
        )
        money_cells = [row[c] for c in money_columns if c is not None]
        if not date_cell and not any(money_cells):
            continue  # footer or "pending" line with nothing to import
        try:
            posted_on = datetime.strptime(date_cell, mapping.date_format).date()  # noqa: DTZ007
        except ValueError:
            raise StatementError(
                "csv_row_invalid", f"Row {line}: unreadable date {date_cell!r}", row=line
            ) from None
        try:
            amount = _row_amount(row, mapping, currency)
        except AmountError:
            raise StatementError(
                "csv_row_invalid", f"Row {line}: unreadable amount", row=line
            ) from None
        description = clean_description(row[mapping.description_column])
        if not description:
            raise StatementError("csv_row_invalid", f"Row {line}: empty description", row=line)
        statement.rows.append(ParsedRow(posted_on, description, amount))
        if mapping.balance_column is not None and row[mapping.balance_column]:
            try:
                balance = parse_amount_cents(row[mapping.balance_column], currency)
            except AmountError:
                continue
            if last_balance is None or posted_on >= last_balance[0]:
                last_balance = (posted_on, balance)
    if not statement.rows:
        raise StatementError("csv_empty", "No transactions found in the file")
    if last_balance:
        statement.balance_on, statement.balance_cents = last_balance
    return statement


def _row_amount(row: list[str], mapping: CsvMapping, currency: str) -> int:
    if mapping.amount_column is not None:
        amount = parse_amount_cents(row[mapping.amount_column], currency)
    else:
        assert mapping.debit_column is not None and mapping.credit_column is not None
        debit_cell, credit_cell = row[mapping.debit_column], row[mapping.credit_column]
        if not debit_cell and not credit_cell:
            raise AmountError("no debit or credit")
        debit = abs(parse_amount_cents(debit_cell, currency)) if debit_cell else 0
        credit = abs(parse_amount_cents(credit_cell, currency)) if credit_cell else 0
        amount = credit - debit
    return -amount if mapping.negate else amount
