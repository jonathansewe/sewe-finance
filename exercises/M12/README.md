# M12 exercise: `parse_amount_cents` with currencies

Rewrite the amount parser yourself in `my_parse_amount.py`, without AI help.

```python
parse_amount_cents(text: str, currency: str = "USD") -> int
```

Return the amount as an integer in the currency's **minor unit**: cents for `USD` and `EUR` (2 decimals), whole francs for `XOF` (0 decimals; the CFA franc has no subunit). Raise `AmountError` (imported for you) for anything you can't read with certainty. `exponent(currency)`, also imported, gives 2 or 0 and raises `ValueError` for an unknown currency.

The rules:

- **Signs.** A leading `-` or the Unicode minus `−`, a trailing `-` (`12.30-`), or parentheses (`(12.30)`) mean negative. A leading `+` is allowed.
- **Currency marks** may sit anywhere and are ignored: `$`, `US$`, `USD`, `€`, `EUR`, `F CFA`, `FCFA`, `CFA`, `XOF`.
- **Spaces group thousands** in French (`1 500`): drop ordinary spaces, no-break spaces (` `) and narrow no-break spaces (` `).
- **Decimal comma.** `1.234,56`, `1234,56` and `12,5` use a comma for decimals.
- **US separators.** `1,234,567.89` uses commas for thousands. Any other comma is unreadable (`1,23,4`).
- **The trap.** For a 0-decimal currency (XOF), `1.500`, `1,500` and `1.234.567` are thousands separators: `1.500` is fifteen hundred francs. For USD, `1.500` stays $1.50 (150).
- **Too many decimals** for the currency is an error: `12.345` in USD, `1500.50` in XOF. Zero decimals are fine (`1500,00` XOF is 1500).
- Never use `float`: `Decimal` keeps `0.10` exact.

Run your version (from `api/`):

```bash
uv run pytest ../exercises/M12
```

Why it matters: the same digits `1.500` are worth 1,500 francs or $1.50 depending on the account. Read with the wrong rule, an amount is off by a factor of 1,000, and every total built on it is wrong. The reference is `parse_amount_cents` in `api/app/services/money.py`; don't open it until your tests pass.
