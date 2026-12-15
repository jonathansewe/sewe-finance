"""Read OFX and QFX statements (QFX is Quicken's name for the same format).

OFX is what banks call "Money / Quicken download". It is a tree of tags:
version 1.x is SGML, where leaf tags have no closing tag (`<TRNAMT>-2.90`),
and 2.x is XML. This small reader handles both by scanning tags in order,
which is all a statement needs. Most transactions carry a FITID, the bank's
own id, which makes deduplication exact; a row without one falls back to
dedupe Rule B instead of being dropped (D-01, D-59).
"""

import html
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

from app.services.money import AmountError, decimal_to_cents
from app.services.parsers import ParsedRow, ParsedStatement, StatementError, clean_description

# <TAG>value  or  </TAG>   (tag names are letters, digits and dots)
_TOKEN = re.compile(r"<(/?)([A-Za-z0-9.]+)>([^<]*)")
_STATEMENTS = ("STMTRS", "CCSTMTRS")


@dataclass
class _Txn:
    fields: dict[str, str] = field(default_factory=dict)


def _ofx_date(value: str) -> date:
    """OFX dates start with YYYYMMDD; time and timezone may follow."""
    digits = value.strip()[:8]
    if not re.fullmatch(r"\d{8}", digits):
        raise ValueError("bad date")
    return date(int(digits[:4]), int(digits[4:6]), int(digits[6:8]))


def _cents(value: str, currency: str) -> int:
    try:
        return decimal_to_cents(Decimal(value.strip().replace(",", ".")), currency)
    except InvalidOperation as exc:
        raise AmountError(value) from exc


def parse_ofx(data: bytes, currency: str = "USD") -> ParsedStatement:
    """Read one statement. The file's CURDEF must match the account's currency (M12)."""
    text = data.decode("utf-8", errors="replace")
    body_start = text.upper().find("<OFX>")
    if body_start < 0:
        raise StatementError("ofx_invalid", "This OFX/QFX file couldn't be read")
    statements = 0
    account_id = ""
    curdef = ""
    balance: dict[str, str] = {}
    transactions: list[_Txn] = []
    current: _Txn | None = None
    stack: list[str] = []  # open aggregate tags, innermost last
    for closing, raw_name, raw_value in _TOKEN.findall(text[body_start:]):
        name, value = raw_name.upper(), html.unescape(raw_value.strip())
        if closing:
            if name == "STMTTRN" and current is not None:
                transactions.append(current)
                current = None
            if name in stack:  # pop back to it (SGML leaves never appear here)
                del stack[stack.index(name) :]
            continue
        if value:  # a leaf: <NAME>value
            if current is not None:
                current.fields.setdefault(name, value)
            elif name == "CURDEF" and stack and stack[-1] in _STATEMENTS:
                curdef = value.upper()
            elif name == "ACCTID" and stack and stack[-1] in ("BANKACCTFROM", "CCACCTFROM"):
                account_id = value
            elif stack and stack[-1] == "LEDGERBAL":
                balance[name] = value
            continue
        stack.append(name)  # an aggregate: <STMTTRN>, <LEDGERBAL>...
        if name in _STATEMENTS:
            statements += 1
        elif name == "STMTTRN":
            if current is not None:  # SGML file that never closed the last one
                transactions.append(current)
            current = _Txn()
    if current is not None:
        transactions.append(current)
    if statements != 1:
        raise StatementError(
            "ofx_multiple_accounts" if statements else "ofx_invalid",
            "Export one account per file" if statements else "The file has no statement",
        )
    if curdef and curdef != currency:
        # Reading CFA francs as dollars would be off by 100x: refuse instead.
        raise StatementError(
            "currency_mismatch",
            f"This file is in {curdef} but the account is in {currency}",
        )
    parsed = ParsedStatement()
    digits = "".join(ch for ch in account_id if ch.isdigit())
    parsed.last4 = digits[-4:] if len(digits) >= 4 else None  # never keep more (SPEC 6.3)
    for number, txn in enumerate(transactions, start=1):
        f = txn.fields
        try:
            posted_on = _ofx_date(f["DTPOSTED"])
            amount = _cents(f["TRNAMT"], currency)
        except (KeyError, ValueError, AmountError):
            raise StatementError(
                "ofx_invalid", f"Transaction {number} is unreadable", row=number
            ) from None
        payee = f.get("NAME") or f.get("PAYEE") or ""
        memo = f.get("MEMO", "")
        text_value = payee if not memo or memo.casefold() in payee.casefold() else f"{payee} {memo}"
        description = clean_description(text_value or memo)
        if not description:
            raise StatementError(
                "ofx_invalid", f"Transaction {number} has no description", row=number
            )
        fitid = f.get("FITID", "").strip()[:255] or None
        parsed.rows.append(ParsedRow(posted_on, description, amount, fitid=fitid))
    if not parsed.rows:
        raise StatementError("ofx_empty", "No transactions found in the file")
    if "BALAMT" in balance and "DTASOF" in balance:
        try:
            parsed.balance_cents = _cents(balance["BALAMT"], currency)
            parsed.balance_on = _ofx_date(balance["DTASOF"])
        except (ValueError, AmountError):
            pass  # a balance is a bonus; the transactions are what matter
    return parsed
