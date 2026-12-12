# Deploy walkthrough: one step at a time, with a check

Use this with `docs/DEPLOY.md` open beside it. Do one step in the
dashboard, run its check (or paste the result to Claude), and move on only
when the check passes. Each check only *reads*; none of them changes
anything. Commands work in Git Bash or any terminal.

| Step (DEPLOY.md) | You do | Check: it passes when |
|---|---|---|
| 1. Neon | Create project `sewe-finance`, Postgres 16, US East; copy the **direct** URL | The URL host has **no** `-pooler`, it ends `?sslmode=require`, and you changed `postgresql://` to `postgresql+psycopg://` |
| 2. Resend | Add domain `jonathansewe.com`; create a sending-only API key | Resend lists 3 DNS records to add; the key starts `re_` and is saved in your password manager |
| 3. Cloudflare (email) | Add Resend's records exactly | `nslookup -type=TXT resend._domainkey.jonathansewe.com` shows a `p=` value, and `nslookup -type=MX send.jonathansewe.com` shows an answer |
| 4. Render | New Blueprint from `main`; paste `DATABASE_URL`, `DATA_ENCRYPTION_KEY` (saved first!), `RESEND_API_KEY` | `curl https://<your-service>.onrender.com/api/v1/health` prints `{"status":"ok","database":"ok"}`. If the deploy log says `Unsafe production settings: ...`, it names the variable to fix |
| 5. Cloudflare (API) | CNAME `api.finance` → Render's target, **grey cloud** | `curl -sI https://api.finance.jonathansewe.com/api/v1/health` starts `HTTP/2 200` |
| 6. Vercel | Import repo, Root Directory `app`, set `EXPO_PUBLIC_API_URL`, deploy, add domain | The `*.vercel.app` preview opens the sign-in screen (it can't sign in: that's intended) |
| 7. Cloudflare (web) | CNAME `finance` → Vercel's target, **grey cloud** | `curl -sI https://finance.jonathansewe.com` shows `HTTP/2 200` and a `content-security-policy` header |
| 8. Resend | Wait for **Verified** | Resend → Domains shows Verified |
| 9. Smoke test | Sign up on the live site, TOTP, passkey, reload, log out, passkey sign-in | You stay signed in after reload; the code email's "Show original" says SPF, DKIM, DMARC **PASS** |
| 10-11. Real client IPs | Follow DEPLOY.md exactly (phone on mobile data, then the curl loop) | Your laptop still signs in while the phone is blocked, **and** the curl loop's last line is `429` |
| 12. Housekeeping | Confirm "Protect main" is Active | GitHub → Settings → Rules shows it **Active** |
| Backups | Healthchecks, private R2 bucket with 30-day rule, 7 secrets, then `BACKUP_ENABLED=true`, run once | Actions → backup run is green and Healthchecks shows the check **up** |
| Restore drill | Follow DEPLOY.md "Restore" into a new local database | `select version_num from alembic_version` returns the latest migration |

## When a check fails

Stop there and paste the exact output (never a secret, key or password) to
Claude. The "When something breaks" table at the end of `docs/DEPLOY.md`
covers the usual causes.

## What only you can do

Create the accounts, enter billing details, generate and store
`DATA_ENCRYPTION_KEY` and the backup passphrase, and click through each
dashboard. Claude can read each check's output and tell you what it means.
