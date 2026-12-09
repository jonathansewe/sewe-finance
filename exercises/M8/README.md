# M8 exercise: `build_export_bundle`

Rewrite the data export yourself in `my_build_export_bundle.py`, without AI help.

```python
build_export_bundle(user_data: Mapping[str, Any]) -> bytes   # a zip file
```

`user_data` is a dict: `user_id`, optional `settings`, and lists of row dicts named `accounts`, `transactions`, `categories` (each row has its own `user_id`).

- The zip holds exactly two files: **`data.json`** and **`transactions.csv`**.
- **Only this user's rows.** A row whose `user_id` isn't `user_data["user_id"]` appears nowhere, in either file.
- **Only allowed fields.** `accounts` keep `id`, `nickname`; `transactions` keep `id`, `account_id`, `posted_on`, `description`, `amount_cents`, `category_id`, `is_cash`; `categories` keep `id`, `name`. Anything else (say `password_hash` or `dedupe_hash`) is dropped.
- **Cents stay cents.** Amounts are the integers in `amount_cents`, in the JSON and in the CSV. Never `-12.5`.
- `data.json` is `{"accounts": [...], "transactions": [...], "categories": [...]}`.
- `transactions.csv` has the header `posted_on,description,amount_cents,category,account,is_cash`, one line per transaction. `category` and `account` are the **names** (empty if unknown); `is_cash` is `true` or `false`.
- A CSV cell that starts with `=`, `+`, `-` or `@` gets a `'` in front, so a spreadsheet never runs it as a formula.

Run your version (from `api/`):

```bash
uv run pytest ../exercises/M8
```

Hint: `zipfile.ZipFile(io.BytesIO(), "w")` and `writestr`; `csv.writer` on an `io.StringIO`. UUIDs aren't JSON: `json.dumps(..., default=str)`. The reference is `api/app/services/export_bundle.py` (it does a bit more); don't open it until your tests pass.
