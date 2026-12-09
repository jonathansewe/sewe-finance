# M4 exercise: `categorize`

Rewrite the rule-matching decision yourself in `my_categorize.py`, without AI help.

```python
categorize(description: str, user_rules: list[RuleSpec], builtin_rules: list[tuple[str, UUID]]) -> UUID | None
```

- Try the user's rules first: all `exact` rules, then all `contains`, then all `regex`. Within one type, keep the order given. The first match wins.
- `exact`: the normalized description equals the normalized pattern. `contains`: the normalized pattern is inside the normalized description. Normalize with `normalize_v1` (from M3).
- `regex`: case-insensitive search. Use `re2` (`import re2`), like the app: it never hangs.
- Then the built-in `(keyword, category_id)` pairs, in order. A keyword must match as a **whole word** in the normalized description: `"mta"` matches `"mta*nyct paygo"` but not `"montana"`.
- Nothing matched → `None` (the AI gets it later).

Run your version (from `api/`):

```bash
uv run pytest ../exercises/M4
```

Hint: `sorted(rules, key=...)` is stable, so it keeps the given order within each type. The reference is `api/app/services/categorizer.py`; don't open it until your tests pass.
