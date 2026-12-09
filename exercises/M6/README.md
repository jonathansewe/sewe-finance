# M6 exercise: `match_receipt_to_transaction`

Rewrite receipt matching yourself in `my_match_receipt.py`, without AI help.

```python
match_receipt_to_transaction(total_cents, purchased_on, candidates) -> uuid.UUID | None
```

- `total_cents` is positive (what the receipt says you paid). A card charge is **negative**, so a receipt of `4218` matches a candidate with `amount_cents == -4218`. Refunds (positive) never match.
- A candidate fits when the amount matches **exactly** and its `posted_on` is within **3 days** of `purchased_on`, either side (3 is in, 4 is out).
- Of the fits, return the `id` of the closest date. Ties: the earlier `posted_on`, then the smaller `str(id)`, so the answer never depends on input order.
- No fit → `None`. Never raise on an empty list.

Run your version (from `api/`):

```bash
uv run pytest ../exercises/M6
```

Hint: `min(fits, key=...)` with a tuple key breaks ties for you. The reference is `api/app/services/receipts.py`; don't open it until your tests pass.
