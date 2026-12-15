"""Multi-currency (M12): US dollars, euros and CFA francs side by side.

The rules under test (D-86..D-89):
- An amount is an integer in its currency's minor unit: cents for USD and
  EUR, whole francs for XOF (which has no subunit).
- The account decides how a statement's numbers are read: "1.500" is
  fifteen hundred francs on an XOF account and $1.50 on a USD one.
- Reports cover one currency at a time; nothing is ever converted or summed
  across currencies.
"""

from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.services.money import AmountError, decimal_to_cents, parse_amount_cents
from app.services.parsers import StatementError
from app.services.parsers.ofx_parser import parse_ofx
from app.services.report_text import money, plain_amount
from tests.banking_helpers import all_transactions, bank_user, import_file, new_account, upload
from tests.conftest import Outbox

# --- parsing ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "currency", "minor"),
    [
        ("1 500 F CFA", "XOF", 1500),
        ("1.500", "XOF", 1500),  # a dot groups thousands when there are no decimals
        ("1,500", "XOF", 1500),
        ("1.234.567", "XOF", 1234567),
        ("-25000", "XOF", -25000),
        ("(3 000 FCFA)", "XOF", -3000),
        ("1500,00", "XOF", 1500),  # zero decimals are harmless
        ("1 234,56 €", "EUR", 123456),
        ("1 234,56 €", "EUR", 123456),  # French Intl output, pasted
        ("EUR 12.30", "EUR", 1230),
        ("EUR -3.20", "EUR", -320),  # a sign after the mark
        ("$-4.00", "USD", -400),
        ("1.500", "USD", 150),  # unchanged: a dollar amount with a decimal point
        ("$1,234.56", "USD", 123456),
    ],
)
def test_amounts_are_read_in_the_accounts_currency(text: str, currency: str, minor: int) -> None:
    assert parse_amount_cents(text, currency) == minor


@pytest.mark.parametrize("text", ["1500.50", "12.5", "0,25"])
def test_francs_have_no_decimals(text: str) -> None:
    with pytest.raises(AmountError):
        parse_amount_cents(text, "XOF")


def test_decimal_to_minor_units() -> None:
    assert decimal_to_cents(Decimal("-1500"), "XOF") == -1500
    assert decimal_to_cents(Decimal("12.30"), "EUR") == 1230
    with pytest.raises(AmountError):
        decimal_to_cents(Decimal("1.5"), "XOF")


def test_unknown_currency_is_a_programming_error() -> None:
    with pytest.raises(ValueError, match="unsupported currency"):
        parse_amount_cents("1", "GBP")


# --- formatting (PDF/CSV), matching the app's Intl output ------------------------


@pytest.mark.parametrize(
    ("currency", "language", "text"),
    [
        ("USD", "en", "-$1,234.56"),
        ("EUR", "en", "-€1,234.56"),
        ("EUR", "fr", "-1 234,56 €"),
        ("XOF", "en", "-F CFA 123,456"),
        ("XOF", "fr", "-123 456 F CFA"),
        ("XOF", "es", "-F CFA 123,456"),
    ],
)
def test_money_text(currency: str, language: str, text: str) -> None:
    assert money(-123456, language, currency) == text


def test_plain_amount_has_the_currencys_decimals() -> None:
    assert plain_amount(-123456, "XOF") == "-123456"
    assert plain_amount(5, "EUR") == "0.05"


# --- OFX -------------------------------------------------------------------------

OFX = """<OFX><BANKMSGSRSV1><STMTTRNRS><STMTRS><CURDEF>{cur}</CURDEF>
<BANKACCTFROM><ACCTID>00012345</ACCTID></BANKACCTFROM><BANKTRANLIST>
<STMTTRN><DTPOSTED>20261005</DTPOSTED><TRNAMT>{amt}</TRNAMT><FITID>1</FITID>
<NAME>ORANGE MONEY</NAME></STMTTRN></BANKTRANLIST>
<LEDGERBAL><BALAMT>250000</BALAMT><DTASOF>20261031</DTASOF></LEDGERBAL>
</STMTRS></STMTTRNRS></BANKMSGSRSV1></OFX>"""


def test_ofx_in_francs() -> None:
    parsed = parse_ofx(OFX.format(cur="XOF", amt="-15000").encode(), "XOF")
    assert parsed.rows[0].amount_cents == -15000
    assert parsed.balance_cents == 250000


def test_ofx_currency_must_match_the_account() -> None:
    # Read as dollars, 15,000 francs would become 1,500,000 "cents": refuse.
    with pytest.raises(StatementError) as caught:
        parse_ofx(OFX.format(cur="XOF", amt="-15000").encode(), "USD")
    assert caught.value.code == "currency_mismatch"


# --- accounts, imports and reports through the API -------------------------------

FRANCS_CSV = (
    "Date,Libellé,Montant\n"
    '2026-10-02,SALAIRE,"450.000"\n'
    "2026-10-05,ORANGE MONEY,-15.000\n"
    "2026-10-09,MARCHE SANDAGA,-7.500\n"
).encode()


@pytest.fixture
def h(client: TestClient, outbox: Outbox) -> dict[str, str]:
    return bank_user(client, outbox)


def get(client: TestClient, h: dict[str, str], path: str, **params: Any) -> Any:
    r = client.get(f"/api/v1/{path}", headers=h, params=params)
    assert r.status_code == 200, r.text
    return r.json()


def test_franc_account_end_to_end(client: TestClient, h: dict[str, str]) -> None:
    usd = new_account(client, h, "Chase")
    xof = new_account(client, h, "Ecobank", currency="XOF")
    import_file(client, h, usd, "report_fixture.csv")
    import_file(client, h, xof, "francs.csv", FRANCS_CSV)

    accounts = {a["nickname"]: a for a in get(client, h, "accounts")}
    assert accounts["Ecobank"]["currency"] == "XOF"
    assert accounts["Ecobank"]["current_balance_cents"] == 450000 - 15000 - 7500
    assert accounts["Chase"]["currency"] == "USD"

    rows = all_transactions(client, h, account=xof)
    assert {(t["amount_cents"], t["currency"]) for t in rows} == {
        (450000, "XOF"),
        (-15000, "XOF"),
        (-7500, "XOF"),
    }

    month = {"period": "month", "on": "2026-10-14"}
    assert get(client, h, "reports/currencies") == {"items": ["USD", "XOF"]}
    # The dollar report is exactly what it was before francs existed.
    dollars = get(client, h, "reports/summary", **month)
    assert (dollars["currency"], dollars["spent_cents"], dollars["income_cents"]) == (
        "USD",
        13011,
        124000,
    )
    francs = get(client, h, "reports/summary", currency="XOF", **month)
    assert (francs["currency"], francs["spent_cents"], francs["income_cents"]) == (
        "XOF",
        22500,
        450000,
    )
    assert get(client, h, "reports/trend", currency="XOF", **month)["currency"] == "XOF"
    assert get(client, h, "reports/by-category", currency="XOF", **month)["total_spent_cents"] == (
        22500
    )
    euros = get(client, h, "reports/summary", currency="EUR", **month)
    assert euros["transaction_count"] == 0

    r = client.get(
        "/api/v1/reports/export", headers=h, params={"format": "csv", "currency": "XOF", **month}
    )
    assert 'filename="sewe-2026-10-01-2026-10-31-XOF.csv"' in r.headers["content-disposition"]
    lines = r.content.decode("utf-8-sig").splitlines()
    assert lines[0].endswith(",Currency") and len(lines) == 4
    assert "2026-10-05,ORANGE MONEY,-15000,Uncategorized,Ecobank,XOF" in lines
    pdf = client.get(
        "/api/v1/reports/export", headers=h, params={"format": "pdf", "currency": "XOF", **month}
    )
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")


def test_unsupported_currency_is_refused(client: TestClient, h: dict[str, str]) -> None:
    r = client.post(
        "/api/v1/accounts", headers=h, json={"nickname": "X", "type": "checking", "currency": "GBP"}
    )
    assert r.status_code == 422
    r = client.get("/api/v1/reports/summary", headers=h, params={"currency": "GBP"})
    assert r.status_code == 422


def test_currency_locks_once_the_account_has_transactions(
    client: TestClient, h: dict[str, str]
) -> None:
    account = new_account(client, h, "Wave")
    # Empty: a wrong pick is fixable.
    r = client.patch(f"/api/v1/accounts/{account}", headers=h, json={"currency": "XOF"})
    assert r.status_code == 200 and r.json()["currency"] == "XOF"
    import_file(client, h, account, "francs.csv", FRANCS_CSV)
    r = client.patch(f"/api/v1/accounts/{account}", headers=h, json={"currency": "EUR"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "account_currency_locked"
    # Same currency, or other fields: still fine.
    r = client.patch(
        f"/api/v1/accounts/{account}", headers=h, json={"currency": "XOF", "nickname": "Wave SN"}
    )
    assert r.status_code == 200 and r.json()["nickname"] == "Wave SN"


def test_franc_amount_with_cents_is_a_clear_row_error(
    client: TestClient, h: dict[str, str]
) -> None:
    account = new_account(client, h, "Ecobank", currency="XOF")
    r = upload(client, h, account, "bad.csv", b"Date,Description,Amount\n2026-10-01,X,1500.50\n")
    assert r.status_code == 422 and r.json()["error"]["code"] == "csv_row_invalid"


def test_ofx_currency_mismatch_through_the_api(client: TestClient, h: dict[str, str]) -> None:
    account = new_account(client, h, "Chase")
    data = OFX.format(cur="XOF", amt="-15000").encode()
    r = upload(client, h, account, "x.ofx", data)
    assert r.status_code == 422 and r.json()["error"]["code"] == "currency_mismatch"
