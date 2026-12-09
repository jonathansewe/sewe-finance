# M9 exercise: `validate_production_settings`

Rewrite the production safety check yourself in `my_validate_production_settings.py`, without AI help.

```python
validate_production_settings(settings) -> list[str]
```

`settings` is any object with these attributes: `jwt_secret`, `data_encryption_key`, `forwarded_allow_ips`, `email_provider`, `resend_api_key`, `cookie_secure`. Return a list of problems, one plain sentence each. An empty list means safe.

Report a problem when:

- `jwt_secret` equals the development value `DEV_JWT_SECRET` **or** is shorter than 32 characters.
- `data_encryption_key` equals `DEV_DATA_ENCRYPTION_KEY`.
- `forwarded_allow_ips` (comma-separated, spaces allowed, empty entries ignored) names nothing but `127.0.0.1` / `::1` (this includes an empty string), **or** contains `*`. Report only one problem for this setting.
- `email_provider` is not `"resend"`, **or** `resend_api_key` is empty.
- `cookie_secure` is false.

Report **every** problem at once, not just the first: a failed deploy that names one problem at a time costs a redeploy each. Don't mutate `settings`. The tests check that each message names the variable (for example `JWT_SECRET`), so you can see which check fired.

Both constants are imported for you from `app.config`.

Run your version (from `api/`):

```bash
uv run pytest ../exercises/M9
```

Why it matters: a production server running with the development JWT secret lets anyone mint valid logins. The reference is `validate_production_settings` in `api/app/config.py`; don't open it until your tests pass.
