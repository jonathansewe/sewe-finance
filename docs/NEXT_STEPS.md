# Next steps (as of 2026-12-12)

The code for milestones M1-M9 is merged. What's left needs you, or is a
known limit to fix later. Details live in `docs/DEPLOY.md` and
`docs/OPEN_QUESTIONS.md`.

## Needs you

| # | What | Why it needs you | Where |
|---|---|---|---|
| 1 | Create the accounts and deploy: Neon, Resend, Render, Vercel, Cloudflare DNS | Your accounts, billing and domain | `docs/DEPLOY_WALKTHROUGH.md` (step + check), `docs/DEPLOY.md` steps 1-12, Q24 |
| 2 | Turn on R2 in the Cloudflare dashboard; make the receipts and backup buckets | R2 is not enabled on the account yet (the API says so) | `docs/DEPLOY.md`, "Nightly backup" |
| 3 | Generate `DATA_ENCRYPTION_KEY` and the backup passphrase; save both in your password manager | Losing either makes data unreadable forever, so only you should hold them | `docs/DEPLOY.md` step 4, backup step 3 |
| 4 | Healthchecks account, backup secrets, then set `BACKUP_ENABLED=true` | Until then the backup workflow is skipped on purpose | `docs/DEPLOY.md`, Q15 |
| 5 | An Anthropic API key, then run the three live checks | AI features are only tested against scripted fakes so far | Q20, Q22, Q23 |
| 6 | Import a real statement from your bank | M3's last acceptance check | Q19 |
| 7 | Do exercises M1-M9 yourself | Your learning goal; the stubs fail until you write them | `exercises/*/README.md` |
| 8 | Decide: make "E2E smoke" a required check | A ruleset change only you make | Q21 |
| 9 | Decide: delete the old merged branches | They still hold the old commits with session links | `m2-auth` ... `m9-ship`, `hardening-csp-backup`, `deploy-early` |
| 10 | Decide: Render free or Starter ($7/month) | Free sleeps after 15 min; first request takes ~1 min | Q17 |

## Security review (2026-12-12, code read, no live system)

Checked, no problem found:
- **Every data query is scoped to the signed-in user.** Lookups not filtered by `user_id` act on objects already fetched with an ownership check, or are sign-in lookups by email or passkey credential.
- **Brute-force limits** on login, the email code (also 5 tries per code), TOTP, recovery codes, passkey login and account deletion.
- **Upload limits**: statements 5 MB, photos 10 MB, both checked from `Content-Length` before reading; image decompression bombs are capped (`MAX_IMAGE_PIXELS`) and caught.
- **Dependencies**: no known Python vulnerabilities (`pip-audit`); app advisories are in build/test tooling only (draft PR #14 removes the critical and high ones).

Known limits (documented, not bugs):
- Rate-limit counters live in one process: they reset on restart and aren't shared. Fine for one Render instance; move them to Postgres or Redis before running two.
- The Content-Security-Policy hasn't been tried on the real Vercel deployment yet.
- Native (iOS/Android) passkeys are V1.1 (D-22).
