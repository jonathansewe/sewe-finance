"""CSV and OFX/QFX parsing (services/parsers) on invented sample files."""

from datetime import date

import pytest

from app.services.parsers import StatementError, clean_description, decode_text, detect_file_type
from app.services.parsers.csv_parser import (
    CsvMapping,
    header_signature,
    parse_csv,
    read_table,
    suggest_mapping,
)
from app.services.parsers.ofx_parser import parse_ofx
from tests.banking_helpers import FIXTURES


def table(name: str):  # type: ignore[no-untyped-def]
    return read_table(decode_text((FIXTURES / name).read_bytes()))


# --- file type and cleaning ---------------------------------------------------


def test_detects_type_from_content_first() -> None:
    assert detect_file_type("x.csv", b"Date,Amount\n") == "csv"
    assert detect_file_type("x.qfx", b"OFXHEADER:100\n<OFX>") == "qfx"
    assert detect_file_type("download.txt", b"  <?xml?><OFX></OFX>") == "ofx"
    with pytest.raises(StatementError) as err:
        detect_file_type("x.pdf", b"%PDF-1.7")
    assert err.value.code == "file_type_unsupported"
    with pytest.raises(StatementError):
        detect_file_type("x.ofx", b"Date,Amount\n")


def test_full_card_numbers_never_survive() -> None:
    assert (
        clean_description("PAYMENT 4111 1111 1111 1234 THANK YOU") == "PAYMENT ••••1234 THANK YOU"
    )
    assert clean_description("ACH 000123456789012") == "ACH ••••9012"
    assert clean_description("STORE #212  NYC") == "STORE #212 NYC"  # short numbers stay


def test_decodes_windows_1252() -> None:
    assert decode_text("Café".encode("cp1252")) == "Café"
    assert decode_text("﻿Date".encode()) == "Date"  # BOM removed


# --- CSV ----------------------------------------------------------------------


def test_simple_csv_is_detected_with_confidence() -> None:
    t = table("statement_oct_1_15.csv")
    mapping, sure = suggest_mapping(t)
    assert sure and mapping is not None
    rows = parse_csv(t, mapping).rows
    assert len(rows) == 8
    assert (rows[1].posted_on, rows[1].amount_cents, rows[1].description) == (
        date(2026, 10, 3),
        -290,
        "MTA*NYCT PAYGO",
    )


def test_preamble_debit_credit_and_balance() -> None:
    t = table("debit_credit_with_preamble.csv")
    assert t.header == ["Posting Date", "Details", "Debit", "Credit", "Balance"]
    assert t.first_row_number == 6
    mapping, _ = suggest_mapping(t)
    assert mapping is not None
    assert (mapping.debit_column, mapping.credit_column, mapping.balance_column) == (2, 3, 4)
    statement = parse_csv(t, mapping)
    assert [r.amount_cents for r in statement.rows] == [-4218, 124000, -30000]
    assert statement.rows[2].description == "CARD PAYMENT ••••1234"
    assert (statement.balance_on, statement.balance_cents) == (date(2026, 10, 4), 289782)


def test_ambiguous_dates_need_the_user() -> None:
    t = table("ambiguous_dates.csv")
    assert t.delimiter == ";"
    mapping, sure = suggest_mapping(t)
    assert mapping is not None and not sure  # 03/04: March 4th or 3 April?
    mapping.date_format = "%d/%m/%Y"
    rows = parse_csv(t, mapping).rows
    assert rows[0].posted_on == date(2026, 4, 3) and rows[2].amount_cents == 185000


def test_headerless_csv_is_read_by_content() -> None:
    t = table("headerless.csv")
    assert not t.has_header and t.header[0] == "Column 1"
    mapping, _ = suggest_mapping(t)
    assert mapping is not None
    assert (mapping.date_column, mapping.amount_column, mapping.description_column) == (0, 1, 4)


def test_a_bad_row_stops_the_import_with_its_line_number() -> None:
    t = table("bad_row.csv")
    mapping, _ = suggest_mapping(t)
    mapping = mapping or CsvMapping(0, 1, "%Y-%m-%d", amount_column=2)
    with pytest.raises(StatementError) as err:
        parse_csv(t, mapping)
    assert err.value.code == "csv_row_invalid" and err.value.row == 5


def test_negate_flips_card_exports() -> None:
    t = read_table("Date,Description,Amount\n2026-10-01,STORE,12.00\n")
    statement = parse_csv(t, CsvMapping(0, 1, "%Y-%m-%d", amount_column=2, negate=True))
    assert statement.rows[0].amount_cents == -1200


@pytest.mark.parametrize(
    "bad",
    [
        {"date_column": 0, "description_column": 0, "date_format": "%Y-%m-%d", "amount_column": 2},
        {"date_column": 0, "description_column": 1, "date_format": "%Y-%m-%d"},
        {"date_column": 0, "description_column": 1, "date_format": "%Y-%m-%d", "amount_column": 9},
        {"date_column": 0, "description_column": 1, "date_format": "%s", "amount_column": 2},
        {"date_column": 0, "description_column": 1, "date_format": "%Y-%m-%d", "wat": 1},
    ],
)
def test_invalid_mappings_are_refused(bad: dict[str, object]) -> None:
    with pytest.raises(StatementError) as err:
        CsvMapping.from_json(bad, 3)
    assert err.value.code == "csv_mapping_invalid"


def test_header_signature_ignores_case_and_spaces() -> None:
    assert header_signature(["Date", " Amount "]) == header_signature(["date", "amount"])
    assert header_signature(["Date", "Amount"]) != header_signature(["Amount", "Date"])


@pytest.mark.parametrize("text", ["", "\n\n", "Date,Description,Amount\n", "just one column\n"])
def test_empty_or_columnless_files(text: str) -> None:
    with pytest.raises(StatementError):
        read_table(text)


# --- OFX / QFX ------------------------------------------------------------------


def test_ofx_1_sgml() -> None:
    s = parse_ofx((FIXTURES / "sample_v1.ofx").read_bytes())
    assert s.last4 == "6789"  # never the full account number
    assert [(r.amount_cents, r.fitid) for r in s.rows][:2] == [
        (-290, "202610030001"),
        (-290, "202610030002"),
    ]
    assert s.rows[2].description == "PAYROLL SAMPLECO DIRECT DEP"  # NAME + MEMO
    assert (s.balance_cents, s.balance_on) == (253125, date(2026, 10, 31))


def test_ofx_2_xml_credit_card() -> None:
    s = parse_ofx((FIXTURES / "sample_v2.ofx").read_bytes())
    assert s.last4 == "4321"
    assert [r.amount_cents for r in s.rows] == [-1645, -8999]
    assert s.balance_cents == -10644


def test_missing_fitid_is_kept_not_dropped() -> None:
    s = parse_ofx((FIXTURES / "no_fitid.qfx").read_bytes())
    assert len(s.rows) == 4
    assert [r.fitid for r in s.rows][:2] == [None, None]


def test_ofx_with_two_accounts_is_refused() -> None:
    data = (FIXTURES / "sample_v1.ofx").read_bytes()
    doubled = data.replace(
        b"</BANKMSGSRSV1>", b"<STMTTRNRS><STMTRS></STMTRS></STMTTRNRS></BANKMSGSRSV1>"
    )
    with pytest.raises(StatementError) as err:
        parse_ofx(doubled)
    assert err.value.code == "ofx_multiple_accounts"


@pytest.mark.parametrize(
    "data",
    [
        b"OFXHEADER:100\nno body",
        b"<OFX><STMTRS><BANKTRANLIST></BANKTRANLIST></STMTRS></OFX>",
        b"<OFX><STMTRS><STMTTRN><DTPOSTED>2026<TRNAMT>-1.00<NAME>X</STMTTRN></STMTRS></OFX>",
        b"<OFX><STMTRS><STMTTRN><DTPOSTED>20261001<TRNAMT>abc<NAME>X</STMTTRN></STMTRS></OFX>",
    ],
)
def test_broken_ofx_is_refused(data: bytes) -> None:
    with pytest.raises(StatementError):
        parse_ofx(data)


def test_ofx_entities_are_decoded() -> None:
    data = (
        b"<OFX><STMTRS><STMTTRN><DTPOSTED>20261001<TRNAMT>-1.00<FITID>A"
        b"<NAME>AT&amp;T</STMTTRN></STMTRS></OFX>"
    )
    assert parse_ofx(data).rows[0].description == "AT&T"
