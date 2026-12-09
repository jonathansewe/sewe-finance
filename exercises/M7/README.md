# M7 exercise: `find_ungrounded_amounts`

Rewrite the chat's "grounding check" yourself in `my_find_ungrounded_amounts.py`, without AI help.

```python
find_ungrounded_amounts(answer_text: str, tool_results: Sequence[object]) -> list[str]
```

It returns the money figures in the AI's answer that **no tool result contains**, as written, in order, each listed once.

- **A money figure** is a number touching a currency mark: `$12`, `$1,234.56`, `US$5`, `USD 7`, or after it: `12.50 USD`, `12,34 $`, `1 234,56 $US`, `12 dollars`, `3 dólares`. Plain numbers (`2026`, `30%`, `11 transactions`) are not money.
- **Cents:** `1,234.56` and `1.234,56` and `1 234,56` are all 123456 cents. Digits after the last `.` or `,` are decimals only when there are 1 or 2 of them (`$1,234` is 1234 dollars, `$12,34` is 12.34).
- **Allowed amounts** come from the tool results (nested dicts and lists): every integer under a key ending `_cents`, and every figure inside a `display` string. Compare **absolute** values: `-$12.00` and `$12.00` are the same amount.
- Everything else is ungrounded, including "about $130" when the tool said $130.11. The model must quote, never round or add.

Run your version (from `api/`):

```bash
uv run pytest ../exercises/M7
```

Hint: `re.finditer` with one pattern that has two alternatives (symbol first, symbol last) does the finding; turning `"1.234,56"` into cents is the fiddly part, so write that as its own function. The reference is `api/app/services/grounding.py`; don't open it until your tests pass.
