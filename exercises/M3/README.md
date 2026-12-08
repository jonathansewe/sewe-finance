# M3 exercise: `compute_dedupe_hashes`

Rewrite the duplicate-detection fingerprints yourself in `my_compute_dedupe_hashes.py`, with only the standard library (`hashlib`, `unicodedata`, `re`). No AI help.

```python
compute_dedupe_hashes(rows: list[DedupeInput], account_id: uuid.UUID) -> list[str]
```

- One SHA-256 hex string per row, in the same order as `rows`.
- **Rule A**, row has a `fitid`: hash `"fitid|{account_id}|{fitid}"`.
- **Rule B**, no `fitid`: hash `"row|{account_id}|{posted_on:YYYY-MM-DD}|{amount_cents}|{normalized}|{n}"`.
  - `normalized`: Unicode NFKC, then `.casefold()`, then every run of whitespace becomes one space, then strip.
  - `n` is the occurrence index: 1 for the first row with this exact (date, cents, normalized) in the file, 2 for the second, and so on. Rule A rows don't count.

Run your version (from `api/`):

```bash
uv run pytest ../exercises/M3
```

Hint: a `dict` from `(date, cents, normalized)` to a count is all the state you need. The reference is `api/app/services/dedupe.py`; don't open it until your tests pass.
