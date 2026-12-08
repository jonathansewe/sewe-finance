"""Shared shapes for statement parsers (CSV, OFX/QFX) and file-type detection.

Every parser turns file bytes into a `ParsedStatement`: rows with a date,
a description, integer cents and (OFX only) the bank's FITID, plus the
last 4 digits of the account and a printed balance when the file has them.
A problem the user must fix raises `StatementError` with a stable code.
"""

import re
from dataclasses import dataclass, field
from datetime import date

MAX_DESCRIPTION = 500


class StatementError(Exception):
    """A file we can't import. `code` is translated by the app."""

    def __init__(self, code: str, message: str, row: int | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.row = row


@dataclass
class ParsedRow:
    posted_on: date
    description: str
    amount_cents: int
    fitid: str | None = None


@dataclass
class ParsedStatement:
    rows: list[ParsedRow] = field(default_factory=list)
    last4: str | None = None
    balance_cents: int | None = None
    balance_on: date | None = None


# 12 to 19 digits, optionally split by spaces or dashes: a card or account number.
_LONG_NUMBER = re.compile(r"\b\d(?:[ -]?\d){11,18}\b")


def clean_description(text: str) -> str:
    """Trim, and never keep a full card/account number (SPEC 6.3).

    "PAYMENT 4111 1111 1111 1234" becomes "PAYMENT ••••1234". This runs
    before hashing, so it must stay deterministic.
    """

    def mask(match: re.Match[str]) -> str:
        digits = re.sub(r"\D", "", match.group(0))
        return "••••" + digits[-4:]

    return _LONG_NUMBER.sub(mask, " ".join(text.split()))[:MAX_DESCRIPTION]


def detect_file_type(filename: str, head: bytes) -> str:
    """Return 'ofx', 'qfx' or 'csv' from the content first, the name second."""
    start = head[:4096].lstrip().upper()
    is_ofx = start.startswith(b"OFXHEADER") or b"<OFX>" in start
    lower = filename.lower()
    if is_ofx:
        return "qfx" if lower.endswith(".qfx") else "ofx"
    if lower.endswith((".ofx", ".qfx")):
        raise StatementError("ofx_invalid", "The file has an OFX name but no OFX content")
    if lower.endswith((".csv", ".txt")):
        return "csv"
    raise StatementError("file_type_unsupported", "Use a .csv, .ofx or .qfx file")


def decode_text(data: bytes) -> str:
    """CSV exports are UTF-8 (often with a BOM) or Windows-1252."""
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")
