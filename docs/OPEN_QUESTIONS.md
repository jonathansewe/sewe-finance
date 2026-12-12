# Open questions for Jonathan

## Answered (2026-11-06)

All twelve v1.1 questions are answered and recorded as decisions:
Q1 → D-15, Q2 → D-02 (kept), Q3/Q4 → D-26, Q5 → D-28, Q6 → D-25,
Q7/Q9 → D-29, Q8 → D-30, Q10 → D-27, Q11 → D-22/D-23, Q12 → D-24.

## Answered (2026-11-11, start of M2; Q13 2026-12-12)

| # | Question | Answer |
|---|---|---|
| Q14 | Turn on branch protection for `main`? | Yes: `main` requires a pull request and 4 passing CI checks. The CI job names are now load-bearing; don't rename them. |
| Q16 | Resend sending address? | `finance@jonathansewe.com` in production (`EMAIL_FROM`); local and CI use the console sender. |
| Q13 | Did the repo rename save? | Yes. On 2026-12-12 GitHub's API returns `jonathansewe/sewe-finance`. |

## Still open

| # | Question | Blocks | My recommendation |
|---|---|---|---|
| Q15 | **Healthchecks.io account for the backup alert** (D-20). | M9 | Create a free Hobbyist account with the email you read daily. |
| Q17 | **Render plan when someone else starts using it:** free (1-minute cold starts) or Starter ($7/month)? | M9 | Free while it's only you; Starter before you share the link. |
| Q18 | **`FORWARDED_ALLOW_IPS` on Render** (D-36). Production refuses `127.0.0.1` and `*`; the right value is the address range Render's proxy uses to reach the container. | M9 (the API won't start in prod without it) | I'll check Render's docs during M9 and test that the per-IP limit sees real client IPs before launch. |
| Q19 | **Import a real statement from your bank** (M3's last acceptance criterion: "a real statement from Jonathan's bank imports"). I can only test with invented files. | Before M4 (M4's 85% categorization target is measured on real-looking rows) | Export one month as CSV (and OFX/QFX if your bank offers it), import both into separate accounts, and tell me the bank's name and any error shown. Don't send me the file. |
| Q20 | **Run the live categorization eval** (D-64). This build environment has no Claude API key. | M4 sign-off | `cd api && ANTHROPIC_API_KEY=… uv run python -m scripts.eval_categorizer` (well under a cent). It prints accuracy against the 85% target and every miss. Also set `ANTHROPIC_API_KEY` on Render so production imports use the AI. |
| Q21 | **Make "E2E smoke (Playwright)" a required check?** (D-68) | Any time | It has been green on PRs #7-#12. Its only red runs were a CI cache-lock timeout after the test had passed (cause found and fixed 2026-12-12: a background `uv run` held uv's cache lock). Once it stays green a few more PRs, add it to the "Protect main" ruleset's required checks: that's a settings change only you make. |
| Q22 | **Run M6 with real things** (M6's "done when": a real receipt photo fills store, total and date). This build environment has no Claude API key and no R2 bucket, so the AI read is only tested with a fake, and R2 only against a mock S3 (`moto`). | M6 sign-off | (1) Create a private R2 bucket `sewe-receipts` and an API token limited to it; set `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET` on Render. (2) Set `ANTHROPIC_API_KEY`. (3) Scan 3 real receipts (one crumpled, one in French or Spanish, one cash) and tell me what it got wrong. Don't send me the photos. Also: drafts are only swept on the user's next scan (D-72); a scheduled cleanup comes in M9. |
| Q23 | **Run the live chat eval** (D-79, M7's "manual live-model eval of ~20 questions"). This build environment has no Claude API key. | M7 sign-off | `cd api && ANTHROPIC_API_KEY=… uv run python -m scripts.eval_chat` (needs the dev database up; creates and deletes a scratch user; under $1). It prints every failed question. Send me the failures (the questions, not your real data). |

| Q24 | **Deploy and verify production** (M9's "done when": sign up on the live site, import a statement, restore a backup). Needs your Neon, Render, Vercel, Resend, Cloudflare and Healthchecks accounts, and the GitHub secrets in `docs/DEPLOY.md`. Nothing has been deployed from this build environment. | M9 sign-off | Follow `docs/DEPLOY.md` steps 1-12, then the Nightly backup section. Also check Q17 (Render plan) and Q18 (`FORWARDED_ALLOW_IPS` value, tested in steps 10-11). |
