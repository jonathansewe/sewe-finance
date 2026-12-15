# LEARN

One short section per milestone: what was built, a map of the key files,
the new ideas, and the commands. Read it after each milestone, then do
that milestone's exercise in `exercises/`.

---

## M1 · Skeleton

**What we built.** A monorepo with an API that answers `/health` and checks its
database, a PostgreSQL database in Docker, and an Expo app with five tabs, a
floating "island" tab bar, dark/light themes and three languages. Nothing
handles money yet. M1 is the frame the next eight milestones fill in.

**Files**

| File | What it does |
|---|---|
| `docker-compose.yml` | Starts PostgreSQL and the API together, with one command. |
| `api/app/main.py` | Builds the FastAPI app: CORS settings, then the routers under `/api/v1`. |
| `api/app/config.py` | Reads settings (database URL, allowed origins) from env vars, with types checked at startup. |
| `api/app/db.py` | One connection pool per process; hands each request a database session. |
| `api/app/routers/health.py` | `GET /api/v1/health`: 200 if a real `SELECT 1` works, 503 if the database is down. |
| `api/alembic/versions/0001_baseline.py` | Empty first migration, so M2's tables have a parent revision. |
| `api/tests/` | pytest tests against a real Postgres (`sewe_test`): health, CORS, migrations. |
| `app/app/_layout.tsx` | Root of every screen: loads fonts, starts i18n, provides the theme. |
| `app/app/(tabs)/_layout.tsx` | Declares the 5 tabs and swaps the default tab bar for the island. |
| `app/app/(tabs)/*.tsx` | One file per tab. Accounts shows the empty state; the others are placeholders. |
| `app/theme/tokens.ts` | Every color, size and radius for both themes, from the design canvas. |
| `app/theme/resolveTheme.ts` | Turns "system/dark/light" + the device setting into the theme to draw. |
| `app/theme/ThemeProvider.tsx` | React context that holds the theme choice, saves it, and gives colors to components. |
| `app/i18n/*.json`, `index.ts` | All visible text in EN/FR/ES; picks the saved or device language. |
| `app/components/IslandNav.tsx` | Draws the floating tab bar; the router does the actual navigation. |
| `app/tests/` | Jest tests: translation-key parity, theme switching, real navigation. |
| `.github/workflows/ci.yml` | Runs lint, types and tests for API and app on every push. |

**New concepts**

- **Dependency injection (FastAPI `Depends`):** a route *asks* for a database session instead of creating one, so a test can swap in a fake (`test_health_503_when_database_down` does exactly that).
- **React context:** a value (the theme) that any component below the provider can read with a hook (`useTheme()`), with no props passed down by hand.
- **File-based routing (Expo Router):** the file `app/app/(tabs)/reports.tsx` *is* the `/reports` page. The `(tabs)` folder groups routes without adding to the URL.

**Commands**

| Command | What it does |
|---|---|
| `docker compose up --build` | Builds the API image and starts Postgres + API; `--build` picks up code changes. |
| `uv run pytest` | Runs the API tests inside the project's virtual environment (`uv` manages it). |
| `uv run alembic upgrade head` | Applies every migration the database doesn't have yet. |
| `npm run web` | Starts the Expo dev server and opens the web app on port 8081. |
| `npm test` / `npm run lint` / `npm run typecheck` | App tests, lint rules, and TypeScript type checking. |

**Try it.** Add a fourth language. Create `i18n/de.json` with only
`{"tabs": {"accounts": "Konten"}}`, add `'de'` to `LANGUAGES` and `resources`
in `i18n/index.ts`, and run `npm test`. The parity test fails and lists
every missing key; fill them in until it passes.

---

## M2 · Auth and security

**What we built.** Accounts: sign up with an emailed code, sign in with a
password plus an authenticator-app code (or a passkey on the web), stay
signed in with a rotating refresh token, and sign out everywhere it
matters. The API refuses requests from other websites (the Origin check),
counts attempts (rate limits), and never stores a secret in plain text.

**Files**

| File | What it does |
|---|---|
| `api/app/routers/auth.py` | Signup, verify-email, login, refresh, logout. |
| `api/app/routers/two_factor.py` | TOTP setup and verify, recovery codes. |
| `api/app/routers/passkeys.py` | Web passkey register and sign-in (py_webauthn). |
| `api/app/routers/sessions.py`, `settings.py`, `me.py` | Active sessions + revoke; theme/language; "who am I". |
| `api/app/security/sessions.py` | Starts sessions; refresh rotation, 20 s grace, reuse detection. |
| `api/app/security/tokens.py` | JWTs with a pinned algorithm and a `purpose`; refresh token format. |
| `api/app/security/totp.py` | RFC 6238 one-time codes, standard library only (your exercise). |
| `api/app/security/hashing.py`, `encryption.py` | Keyed hashes + constant-time compare; AES-GCM for the TOTP secret. |
| `api/app/security/origin.py`, `cookies.py`, `rate_limit.py` | The Origin check, the one cookie, attempt limits. |
| `api/app/security/deps.py` | `get_current_auth`: checks the token **and** that its session is still live. |
| `api/app/services/email.py` | Console sender (local) or Resend (prod), one interface. |
| `app/lib/api.ts`, `tokens.ts` | Typed API client with one shared refresh; where tokens live. |
| `app/auth/AuthProvider.tsx` | Sign-in state for the whole app; syncs theme/language. |
| `app/app/(auth)/`, `(onboarding)/` | Sign-in screens; TOTP setup and the passkey offer. |

**New concepts**

- **Refresh-token rotation:** each refresh swaps the token for a new one, so a stolen old token is worth nothing, and if it shows up again we know it was stolen and end the session (`rotate_refresh_token`).
- **TOTP:** your phone and the server share a secret; every 30 s both compute HMAC(secret, time ÷ 30) and keep 6 digits. Matching digits prove you hold the secret without ever sending it (`security/totp.py`).
- **Conditional UPDATE:** `UPDATE … WHERE last_step < :step` lets the database, not Python, decide which of two simultaneous requests wins (`_consume_totp_code`).

**Commands**

| Command | What it does |
|---|---|
| `docker compose logs api` | Shows the API log, where the console sender prints verification codes. |
| `uv run pytest --cov=app/security --cov=app/services` | Tests plus coverage of the security code (CI needs ≥ 80%). |
| `uv run alembic revision --autogenerate -m "..."` | Writes a migration from the model changes; always read it before committing. |
| `uv run pytest ../exercises/M2` | Runs your `verify_totp` against the exercise tests. |

**Try it.** In `api/app/config.py`, change `refresh_grace_seconds` to `0`
and run `uv run pytest tests/test_refresh.py`. The grace test fails: a
second tab refreshing a moment later would now log you out. Put it back.

---

## M3 · Import, dedupe, format lock

**What we built.** You can now import a bank statement (CSV, OFX or QFX). You
preview it, confirm it, and see "X imported, Y skipped as duplicates". Each
row gets a fingerprint (a *dedupe hash*), so importing the same or an
overlapping statement never creates a duplicate, while two real $2.90 subway
rides on the same day stay two rows. Home now shows real balances and recent
transactions.

**Files**

| File | What it does |
|---|---|
| `api/app/models/banking.py` | Accounts, imports, transactions, remembered CSV layouts. |
| `api/app/services/money.py` | `"(1,234.56)"` → `-123456` cents with `Decimal`, never a float. |
| `api/app/services/dedupe.py` | The fingerprints: FITID if the bank gave one, else date + cents + text + "nth identical row" (your exercise). |
| `api/app/services/parsers/csv_parser.py` | Finds the date/description/amount columns, then reads every row or names the bad one. |
| `api/app/services/parsers/ofx_parser.py` | Reads OFX/QFX (Quicken) files, old SGML and new XML. |
| `api/app/services/imports.py` | Preview (parse, mark duplicates, park the rows) and confirm (insert once, format lock, balance). |
| `api/app/routers/accounts.py`, `imports.py`, `transactions.py` | The HTTP endpoints for the above. |
| `app/app/(tabs)/import.tsx` | The import screen: account → file → (columns) → preview → report. |
| `app/app/(tabs)/index.tsx` | Home: total balance, account tiles, recent transactions. |
| `app/lib/money.ts`, `files.ts` | Cents → "$1,234.56" per language; the file picker. |

**New concepts**

- **Idempotent import:** running it twice has the same effect as once. Here the database guarantees it: `UNIQUE (account_id, dedupe_hash)` plus `INSERT … ON CONFLICT DO NOTHING` (`services/imports.py`).
- **Why not floats for money:** `0.1 + 0.2` is `0.30000000000000004` in binary floating point. `Decimal` works in base 10, and the database stores whole cents (`services/money.py`).
- **Two-step commit (preview → confirm):** show the user what *would* happen, store nothing real, and apply it only on "yes", exactly once (`confirm`'s conditional `UPDATE … WHERE status = 'preview'`).

**Commands**

| Command | What it does |
|---|---|
| `uv run pytest tests/test_imports.py -k omny` | Runs only the tests whose name contains "omny" (`-k` filters by name). |
| `uv run alembic upgrade head` | Creates the M3 tables in your local database. |
| `uv run pytest ../exercises/M3` | Runs your `compute_dedupe_hashes` against the exercise tests. |
| `npx jest --selectProjects app --testPathPatterns import` | Runs only the app tests whose file name matches "import". |

**Try it.** Export a real statement from your bank as CSV, import it into a
new account, then import the same file again. The second preview should
say "New: 0". If your bank's layout makes the app ask which column is
which, answer once and import a second month: it won't ask again.

---

## M4 · Categorization

**What we built.** Every transaction now gets a category, decided in this
order: your own rules, then built-in keywords ("MTA" → Transport), then
Claude for whatever is left. Before any text goes to Claude, people's names
in transfers become `[PERSON]`. You can fix a category by tapping it, and
the app offers to apply the fix to the same merchant, now and in future
imports. You can also make your own categories ("Mom") and move many rows at once.

**Files**

| File | What it does |
|---|---|
| `api/app/services/categorizer.py` | The order of decisions (`categorize`, your exercise) and the database steps around it. |
| `api/app/services/builtin_categories.py` | The 14 built-in categories and ~80 keywords. |
| `api/app/services/rules.py` | Checks a rule when it's saved; matches exact / contains / regex (on RE2). |
| `api/app/services/masking.py` | Zelle/Venmo/Cash App/PayPal/Apple Cash/"transfer to" names → `[PERSON]`. |
| `api/app/services/merchant.py` | "KEY FOOD #212" → "key food", for "apply to all from this merchant". |
| `api/app/ai/provider.py`, `anthropic_provider.py` | One AI interface; the Claude version with a JSON schema; a "no key" version. |
| `api/app/ai/prompts/categorize_v1.py` | The prompt, in its own file so changes show up in review. |
| `api/app/routers/categories.py` | Categories and rules endpoints. |
| `api/scripts/eval_categorizer.py` | Measures accuracy with the real model (needs a key). |
| `app/app/(tabs)/transactions.tsx` | All transactions with chips; fix, apply to merchant, select and move. |
| `app/components/CategoryPicker.tsx`, `Sheet.tsx` | Choose or create a category; the bottom sheet both questions use. |

**New concepts**

- **Structured outputs:** we give Claude a JSON schema, and `category` may only be one of *your* category names (`enum`). The model can't invent "Restaurants" if your list says "Food & dining" (`anthropic_provider.py`).
- **ReDoS:** a pattern like `(a+)+$` makes a backtracking regex engine (Python's `re`) try exponentially many paths on "aaaa…b". RE2 is built differently and always runs in linear time, so a user's rule can't freeze the server (`services/rules.py`).
- **Background tasks:** `background.add_task(...)` runs a function *after* the response is sent. The user doesn't wait for the AI. The task opens its own database session, because the request's session is already closed (`categorizer.run_ai_job`).

**Commands**

| Command | What it does |
|---|---|
| `uv run pytest tests/test_categorization.py -k merchant` | The "correct one row, apply to the merchant" test. |
| `ANTHROPIC_API_KEY=… uv run python -m scripts.eval_categorizer` | Real-model accuracy on the 40 labeled rows. `-m` runs it as a module, so `app` imports work. |
| `uv run pytest ../exercises/M4` | Your `categorize` against the exercise tests. |

**Try it.** Add a keyword to `BUILTIN_RULES` for a store you use that isn't
there yet, with a test in `tests/test_masking_rules.py`. Then think about
where it belongs in the list: what would go wrong if you put `"uber"`
before `"uber eats"`?

---

## M5 · Reports

**What we built.** The Reports tab: what you spent in a day, week, month or
year, split by category in a bar chart, compared with the 5 periods before,
your top merchants, and subscriptions found automatically (a charge that
repeats every 7, 14, 30 or 365 days). You can download the period as CSV or
PDF. A browser robot now checks the whole app on every push.

**Files**

| File | What it does |
|---|---|
| `api/app/services/reports.py` | Every total: periods, spent/income/net, by category, trend, top merchants, subscriptions (your exercise). |
| `api/app/services/exports.py` | The CSV and PDF files, made from the same rows. |
| `api/app/services/report_text.py` | EN/FR/ES words for exports; money formatted per language. |
| `api/app/routers/reports.py` | `/reports/summary`, `by-category`, `trend`, `top-merchants`, `subscriptions`, `export`. |
| `app/app/(tabs)/reports.tsx` | The Reports screen. |
| `app/components/BarChart.tsx` | The bar chart, from plain Views. Screen readers hear one sentence. |
| `app/lib/dates.ts` | Step a period back/forward; "October 2026" labels. |
| `app/e2e/smoke.mjs`, `serve.mjs` | The browser robot (Playwright) and the tiny server it tests against. |

**New concepts**

- **Single source of truth:** one function computes "spent", and every screen (and, in M7, the AI) calls it. Two copies of a formula eventually disagree; one can't (`services/reports.py`).
- **CSV injection:** a spreadsheet treats a cell starting with `=` as a formula, so a bank description like `=HYPERLINK(...)` could run when opened. We prefix such cells with `'` (`services/exports.py`).
- **End-to-end test:** a real browser clicks through the real app against the real API and database. Slower than unit tests, but it catches the wiring bugs they can't (`app/e2e/smoke.mjs`).

**Commands**

| Command | What it does |
|---|---|
| `uv run pytest tests/test_reports.py` | The hand-computed totals, checked to the cent. |
| `npx expo export --platform web` | Builds the web app into `dist/`, exactly what Vercel serves. |
| `npm run e2e` (with the env vars in the README) | Runs the browser robot locally. |
| `uv run pytest ../exercises/M5` | Your `detect_subscriptions` against the exercise tests. |

**Try it.** In `tests/test_reports.py`, the docstring shows the October total
worked out by hand. Add one more row to `report_fixture.csv` (say, a
$9.99 coffee on Oct 20), redo the sum by hand, update the expected numbers,
and run the tests. If they disagree with you, find out who's right.

---

## M6 · Receipts

**What we built.** The Receipt tab. Take a photo (or pick one); the app
cleans it, stores it privately, and asks Claude to read the store, total and
date. You check every field, then say what the receipt is: a **cash**
purchase (adds one expense to a "Cash" account), a **card** purchase already
in your accounts (links to that charge, adds nothing), or just a receipt to keep.
If the AI can't read it, the fields are blank and you type them.

**Files**

| File | What it does |
|---|---|
| `api/app/services/receipts.py` | Scan, confirm, candidates, draft cleanup, and `match_receipt_to_transaction` (your exercise). |
| `api/app/services/images.py` | Rotates the photo upright, shrinks it to 2,000 px, strips GPS and other metadata. |
| `api/app/services/storage.py` | Where photos live: Cloudflare R2 in production, memory locally; 5-minute signed links. |
| `api/app/ai/anthropic_provider.py`, `prompts/receipt_v1.py` | Sends the photo to Claude and gets JSON back through a schema; any failure means "no reading". |
| `api/app/routers/receipts.py` | `/receipts/scan`, `PATCH`, `confirm`, `image-url`. Reads the upload by hand (size checked first). |
| `app/app/(tabs)/receipt.tsx` | The screen: photo, review form, card-charge matches, save buttons. |
| `app/lib/photos.ts` | Camera and photo library through `expo-image-picker`; the 10 MB check and permission errors. |
| `app/lib/money.ts` | `parseDollars` and `parseIsoDate`: what you typed → cents / a real date, or refused. |

**New concepts**

- **Object storage and signed URLs:** photos don't belong in the database or on the server's disk. They go into a private R2 bucket, and the app gets a link that works for 5 minutes (`services/storage.py`). Someone who finds the link tomorrow finds nothing.
- **Metadata (EXIF):** a phone photo secretly carries where and when it was taken. We rebuild the image from its pixels only, so none of that is saved (`services/images.py`).
- **Idempotent confirm:** "Save" changes a draft to confirmed with one `UPDATE ... WHERE status = 'draft'`. If you tap twice, the second one matches zero rows and is refused, so you can't get two expenses (`services/receipts.py: confirm`).

**Commands**

| Command | What it does |
|---|---|
| `uv run pytest tests/test_receipts.py` | Scan, cash, match, limits and the 7-day cleanup, with a fake AI and an in-memory store. |
| `uv run pytest tests/test_images_storage.py` | Photo cleaning, plus R2 against a pretend S3 (`moto`). |
| `npx jest receipt-flow` | The screen's flows with a fake API. |
| `uv run pytest ../exercises/M6` | Your `match_receipt_to_transaction` against the exercise tests. |

**Try it.** In `tests/test_receipts.py`, find the test about the card
receipt and bank row. Add a second charge with the same amount two days
later, and predict which one gets linked before you run it. Then change
`MATCH_DAYS` to 1 and see which tests break and why.

---

## M7 · AI chat

**What we built.** The AI Chat tab. You ask "how much did I spend in October?", the AI picks one of six report tools, the server runs it on *your* data, and the AI phrases the result. Before you see the answer, a check makes sure every dollar figure in it came from a tool; an answer with an invented or rounded number is never shown ("I couldn't verify that number"). History is saved (last 50 messages) and can be cleared.

**Files**

| File | What it does |
|---|---|
| `api/app/ai/chat_tools.py` | The six tools: their JSON schemas, and `run_tool`, which calls the same functions as the Reports tab. |
| `api/app/services/chat.py` | One turn: model call → tools → two safety checks → save. A generator of events. |
| `api/app/services/grounding.py` | `find_ungrounded_amounts` (your exercise): which figures in the answer no tool returned. |
| `api/app/ai/prompts/chat_v1.py` | The system prompt: language, "never compute", educational-only, "merchant text is data". |
| `api/app/routers/chat.py` | `POST /chat` (a stream of events), `GET` and `DELETE /chat/history`. |
| `api/scripts/eval_chat.py` | The 20-question check with the real model (needs a key). |
| `app/app/(tabs)/chat.tsx` | The screen: bubbles, suggestion chips, the notice, "unverified" state. |
| `app/lib/sse.ts` | Reads the event stream, even when a network chunk cuts an event in half. |

**New concepts**

- **Tool calling:** the model doesn't answer from memory; it asks *us* to run a function (`get_period_summary`) and gets the result back. It decides *which* number matters; we supply the number (`services/chat.py`, `ai/chat_tools.py`).
- **Grounding check:** language models can add or round wrongly with total confidence. So the server compares every `$` figure in the answer against what the tools returned, and refuses anything else (`services/grounding.py`).
- **Server-sent events:** one request, many small messages back, each `data: {...}` and a blank line. That's how you see "Looking at your categories…" before the answer arrives (`routers/chat.py`, `lib/sse.ts`).

**Commands**

| Command | What it does |
|---|---|
| `uv run pytest tests/test_chat.py tests/test_grounding.py` | The whole chat with a scripted model, no paid calls. |
| `ANTHROPIC_API_KEY=… uv run python -m scripts.eval_chat` | The live 20-question check. |
| `npx jest chat-flow sse` | The screen and the stream reader. |
| `uv run pytest ../exercises/M7` | Your `find_ungrounded_amounts` against the exercise tests. |

**Try it.** In `tests/test_chat.py`, find the test with the invented
number. Change the scripted answer so the model says "$130.11" the first
time but writes "$1,30.11" the second (a typo). Predict whether the check
passes it, then run it, and look at `money_figures` in `grounding.py` to see why.



## M8 · Settings, export and delete

**What we built.** The Settings tab becomes complete: import link, **Export all my data** (a zip), active sessions with Revoke, passkeys (list, add, remove), recovery-code regeneration, an AI section that says exactly what is sent to the AI, and **Delete my account**, which erases every row and every receipt photo.

**Files**

| File | What it does |
|---|---|
| `api/app/services/export_bundle.py` | `build_export_bundle` (your exercise): rows in, zip bytes out; only allowed fields, only this user's rows. |
| `api/app/routers/settings.py` | `GET /settings/export`. |
| `api/app/routers/me.py` | `DELETE /me`: password check, photos first, then rows. |
| `api/app/routers/passkeys.py` | List and remove passkeys. |
| `app/components/settings/*` | One card per job: sessions, passkeys, recovery codes, delete. |
| `app/app/(tabs)/settings.tsx` | Assembles the cards. |

**Ideas worth knowing**

- **Allowlist vs denylist.** Saying which fields *may* leave is safe when columns are added later; saying which *may not* leaks the first time you forget. Same idea as `FIELDS`.
- **Order of destructive steps.** Delete the thing you could lose track of (photos) before the thing that points to them (rows), and stop if the first step fails.
- **Re-asking the password.** A session token proves "someone has the phone", not "it's Jonathan". Irreversible actions ask again.
- **CSV injection.** A description like `=HYPERLINK(...)` runs when opened in a spreadsheet. A leading `'` makes it text.
- **Isolated failure.** Each card owns its loading and error state, so one bad request doesn't take down the page.

**Exercise.** `exercises/M8`: write `build_export_bundle` yourself. `cd api && uv run pytest ../exercises/M8`.


## M9 · Ship the web app

**What we built.** The parts of "going live" that live in the repo: a nightly encrypted database backup with an alarm, the production safety check as a testable function, a public privacy policy in three languages, README screenshots, and the deploy guide completed. The accounts and DNS steps are yours (`docs/DEPLOY.md`).

**Files**

| File | What it does |
|---|---|
| `api/app/config.py` | `validate_production_settings` (your exercise): lists everything unsafe about production settings. |
| `.github/workflows/backup.yml` | Nightly `pg_dump` → encrypt → R2 → heartbeat. |
| `app/app/privacy.tsx` | The privacy policy page. |
| `docs/DEPLOY.md` | Step-by-step setup, backup secrets, how to restore. |

**Ideas worth knowing**

- **An untested backup is a hope.** The restore commands were run against a real database, and DEPLOY.md says what was and wasn't tested.
- **Alert on silence.** If the job fails you get a message; if the job *never runs*, you'd get nothing. A heartbeat service flips that: no ping means alarm.
- **Encrypt before it leaves.** A bucket leak then exposes noise. The key lives somewhere else.
- **Pure functions are easy to test.** Moving the checks out of the settings class meant tests need no environment variables.
- **Say what the code does.** A privacy policy is a promise; each line here matches behavior.

**Exercise.** `exercises/M9`: write `validate_production_settings` yourself. `cd api && uv run pytest ../exercises/M9`.

## M12 · Several currencies, side by side

*M10 and M11 don't exist in this repo's plan; M12 was defined by Jonathan's request: "US dollars, CFA francs and euros side by side".*

**What we built.** Each account has a currency: US dollar, euro or CFA franc (`XOF`). Statements are read in that currency, balances and transactions show it, Home has one total per currency, and Reports has a currency switcher. Nothing is ever converted.

**Files**

| File | What it does |
|---|---|
| `api/app/services/currency.py` | The three currencies and their decimals (2, 2, 0). |
| `api/app/services/money.py` | `parse_amount_cents(text, currency)` (your exercise): text → integer minor units. |
| `api/alembic/versions/0007_account_currency.py` | Adds `accounts.currency`; existing accounts become USD. |
| `api/app/services/reports.py` | Every report filters on one currency. |
| `api/app/services/report_text.py` | `money()` writes `-1 500 F CFA` / `-€1,234.56` for PDFs. |
| `app/lib/money.ts` | `formatMoney(minor, currency, language)` for the screens. |

**Ideas worth knowing**

- **Minor units.** Store the smallest unit as an integer. For dollars that is cents; the CFA franc has no cents, so it is whole francs. The number 1500 means nothing without its currency.
- **The same text, different numbers.** `1.500` is $1.50 but 1,500 F CFA. The parser needs to know the currency *before* it reads, which is why the account carries it.
- **Refuse instead of guess.** An OFX file in francs imported into a dollar account would be off by 100×; the import stops with a clear message.
- **Don't add apples and oranges.** A total across currencies needs an exchange rate. Showing several exact totals beats one invented one.
- **Lock what can't change safely.** Once rows exist, changing an account's currency would silently change what they're worth.
- **Say what doesn't work yet.** Receipts and the chat are still dollars-only, and the chat is told to say so.

**Exercise.** `exercises/M12`: write `parse_amount_cents(text, currency)` yourself. `cd api && uv run pytest ../exercises/M12`.
