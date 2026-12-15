# SEWE Finance

A personal-finance app that reads your bank statements, sorts every
transaction with rules and AI, and answers questions about your money.
Read-only: it never moves money.

**Status:** milestones M1–M9 done (deploying needs your accounts, see [`docs/DEPLOY.md`](docs/DEPLOY.md)), plus M12: accounts in US dollars, euros and CFA francs, side by side. See [`docs/SPEC.md`](docs/SPEC.md) for
the full plan and [`LEARN.md`](LEARN.md) for a plain-English tour of the code.

<p>
  <img src="docs/screenshots/reports-light.png" width="240" alt="Reports, light theme">
  <img src="docs/screenshots/reports-dark.png" width="240" alt="Reports, dark theme">
  <img src="docs/screenshots/receipt-review.png" width="240" alt="Reviewing a scanned receipt">
</p>

*Screenshots use an invented sample statement, not real data.*

```
Expo app (web, iOS, Android) ──HTTPS──▶ FastAPI ──▶ PostgreSQL
finance.jonathansewe.com                 api.finance.jonathansewe.com
```

| Folder | What's inside |
|---|---|
| `app/` | Expo (React Native) app in TypeScript |
| `api/` | FastAPI backend in Python 3.12 |
| `docs/` | Spec, decision log, open questions |
| `exercises/` | One rewrite-it-yourself exercise per milestone |
| `legacy/` | P1, the original expense-categorizer script |

## Run it locally

You need Docker, Node 22 and [uv](https://docs.astral.sh/uv/).

API + database:

```bash
docker compose up --build
```

Check it: <http://localhost:8000/api/v1/health> should answer `{"status":"ok","database":"ok"}`.

Web app (second terminal):

```bash
cd app && npm install && npm run web
```

Open <http://localhost:8081> in Chrome or Firefox (Safari refuses `Secure`
cookies on `http://localhost`, so sign-in won't survive a reload there).

### Signing up locally

1. Create an account on the sign-up screen.
2. The verification email isn't sent: the console sender prints it to the
   API log. Find the 6-digit code with `docker compose logs api`.
3. Turn on two-factor: scan the QR code with any authenticator app.
   Save the recovery codes it shows; they appear once only.
4. On the web you're offered a passkey. Chrome's DevTools → More tools →
   WebAuthn can emulate one if your laptop has no fingerprint reader.

Auth settings (secrets, email, passkeys, proxy) are listed in
`.env.example`. The defaults work locally; production refuses to start
with them (`api/app/config.py`).

### Scanning a receipt locally

Open the Receipt tab, choose a photo (`api/tests/fixtures/receipt.jpg` is an
invented one). Without `ANTHROPIC_API_KEY` the AI step is skipped, so the
fields come back empty and you type them; with a key they arrive filled.
Without the four `R2_*` settings, photos are kept in memory and vanish when
the API restarts. Both are in `.env.example`.

### Asking the chat

The AI Chat tab needs `ANTHROPIC_API_KEY` (see `.env.example`). Without it,
the tab says the AI isn't available and nothing is saved. Chat answers use
the same numbers as the Reports tab, and a daily limit of 50 questions
applies. `api/scripts/eval_chat.py` is the live check (see LEARN.md, M7).

### Your data

Settings → Data → **Export all my data** downloads a zip (`data.json` plus
`transactions.csv`) in the web app. Settings → **Delete my account** erases
every row and every receipt photo after you re-enter your password.

## Tests

API (needs the database from `docker compose up`):

```bash
cd api && uv sync && uv run pytest
```

App:

```bash
cd app && npm test
```

Exercises (reference solutions, as CI runs them):

```bash
cd api && SOLUTION=reference uv run pytest ../exercises/M2 ../exercises/M3 ../exercises/M4 ../exercises/M5 ../exercises/M6 ../exercises/M7 ../exercises/M8 ../exercises/M9 ../exercises/M12
cd app && SOLUTION=reference npx jest --selectProjects exercises
```

End-to-end smoke test (API and web app running; see `.github/workflows/ci.yml` for the exact setup):

```bash
cd app && API_LOG=/path/to/api.log FIXTURE=../api/tests/fixtures/report_fixture.csv RECEIPT_PHOTO=../api/tests/fixtures/receipt.jpg EXPECT_SPENT='$130.11' REPORT_MONTH='October 2026' npm run e2e
```

CI runs all of it, plus lint and type checks, on every push (`.github/workflows/ci.yml`).
