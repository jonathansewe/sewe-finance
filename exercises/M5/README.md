# M5 exercise: `detect_subscriptions`

Rewrite subscription detection yourself in `my_detect_subscriptions.py`, without AI help.

```python
detect_subscriptions(transactions: list[SubInput]) -> list[Subscription]
```

- Only charges count (`amount_cents < 0`). Group them by `merchant_key(description)` (from M4).
- A group is a subscription when:
  - it has **at least 2** charges;
  - **every** gap between consecutive charges (sorted by date) is within ±3 days of the **same** cadence, one of 7, 14, 30 or 365;
  - every amount is within 10% of the typical amount, where typical = `statistics.median_low` of the positive amounts.
- For each one, return `Subscription(merchant, description=the latest raw description, typical_amount_cents, cadence_days, last_seen_on, next_expected_on=last + cadence days, count)`.
- Sort by typical amount, biggest first, then by merchant.

Run your version (from `api/`):

```bash
uv run pytest ../exercises/M5
```

Hint: `zip(charges, charges[1:])` gives consecutive pairs. The reference is `api/app/services/reports.py`; don't open it until your tests pass.
