# Decisions

Every judgment call, dated. Format: **Decision**, **Reason**, **Rejected
alternative**. Tags like `[D-01]` in `docs/SPEC.md` point here.

Prices and plan limits were checked on 2026-11-06 from the providers' own
pages where possible, and from recent third-party summaries otherwise. They
change often, so re-check them before paying for anything.

---

## D-01 · Deduplicate by FITID, else by an occurrence-indexed row hash
*2026-11-06 · changes the schema · SPEC 5, 5.1, 7.1, M3*

**Decision.**
- OFX/QFX: the bank's `FITID` is the unique key: `dedupe_hash = SHA-256("fitid|" + account_id + "|" + FITID)`. If a row has no FITID, use the CSV rule.
- CSV: `dedupe_hash = SHA-256("row|" + account_id + posted_on + amount_cents + normalized_description + occurrence_index)`, where `occurrence_index` numbers identical rows 1, 2, 3… in file order within one file.
- `UNIQUE (account_id, dedupe_hash)` in the database (was `UNIQUE (user_id, dedupe_hash)`).
- Every import reports "X imported, Y skipped as duplicates"; counts are stored on `imports`.
- `normalize_v1` is frozen (NFKC, casefold, collapse whitespace, trim; digits kept).
- Required tests: two identical $2.90 OMNY rides on one day are both kept; re-importing a file adds 0 rows; two overlapping files give no duplicates and no losses.

**Reason.** The v1.0 hash (`account_id + posted_on + amount_cents + description`)
gave two genuinely different transactions the same key whenever they matched
on all four fields, for example two subway rides on the same day. The second
one was silently dropped as a "duplicate", which made the totals wrong. FITID
is the bank's own answer to "which transaction is this?", so it is the most
reliable key when it exists. When it doesn't, numbering identical rows within
a file keeps them apart, and overlapping files still line up, because both
files number the same identical rows the same way. The unique constraint
makes the database enforce this, so an application bug can't create
duplicates. Freezing the normalizer matters because any change to it changes
every hash.

**Rejected alternatives.**
- *Keep the v1.0 hash:* loses real transactions.
- *File-level dedupe only (`file_sha256`):* catches only byte-identical re-uploads. Overlapping statements would still duplicate rows. `file_sha256` stays, but only as a warning.
- *Treat every row as new and ask the user to resolve duplicates:* moves the system's job onto the user, and they will make mistakes.
- *Include the row's line number in the file:* line numbers shift between two exports of overlapping periods, so overlaps would duplicate.

---

## D-02 · One domain: `app.<domain>` and `api.<domain>`; strict cookie and CORS
*2026-11-06 · SPEC 1, 3, 6.1, 11.3*

> **Status (v1.2): amended by D-15, D-16, D-17.** Hosts are now `finance.jonathansewe.com` / `api.finance.jonathansewe.com`, RP ID is `finance.jonathansewe.com`, and an Origin check is added because SameSite no longer separates Jonathan's projects.

**Decision.**
- Buy one domain. Web at `https://app.<domain>` (Vercel), API at `https://api.<domain>` (Render).
- Web refresh token in an `HttpOnly; Secure; SameSite=Strict` cookie, host-only on `api.<domain>`, `Path=/api/v1/auth/refresh`. Access token in memory only. Native keeps tokens in `expo-secure-store`.
- CORS allows only `https://app.<domain>`, with credentials.
- `WEBAUTHN_RP_ID` = the root domain.
- Fallback: a Vercel rewrite of `/api/:path*` to the API, for preview deployments and for the time before the domain exists. Local dev works without it (see below).

**Reason.** The browser decides whether to send a `SameSite=Strict` cookie by
comparing *sites* (scheme + registrable domain). `*.vercel.app` and
`*.onrender.com` are both on the Public Suffix List, so `x.vercel.app` and
`y.onrender.com` are different sites. The refresh cookie would never reach
the API, and users would be logged out every 15 minutes. Under one domain,
`app.` and `api.` are the same site, so Strict works, and Strict is also the
strongest CSRF defense cookies offer. CORS with credentials cannot use `*`,
and allowing one exact origin is the safe setting anyway. WebAuthn binds
passkeys to an RP ID. Using the root domain lets `app.<domain>` and the
native apps in M9 share one set of passkeys.

**On the local-dev fallback (a correction to the request).** The request said
"fallback for local dev: Vercel rewrites proxying /api". Rewrites run only on
Vercel's servers, or locally under `vercel dev`; plain `npm run web` ignores
`vercel.json`. They also aren't needed locally, because `localhost:8081` and
`localhost:8000` are the **same site** (a site ignores the port). Chrome and
Firefox accept `Secure` cookies on `http://localhost`. The spec therefore
documents three cases: local dev works as-is (CORS origin
`http://localhost:8081`); `vercel dev` reproduces the rewrite setup on a
laptop if wanted; and the rewrite is the real fallback for Vercel preview
URLs. See OPEN_QUESTIONS Q2.

**Rejected alternatives.**
- *Default host URLs (`*.vercel.app` + `*.onrender.com`) with `SameSite=None`:* works, but gives up Strict's CSRF protection and adds a CSRF-token system to build and test. It also does nothing for the WebAuthn RP ID, which still needs a real domain.
- *Refresh token in `localStorage`:* any XSS bug could steal a 30-day credential.
- *Rewrites as the main production setup (no `api.` subdomain):* every API request would make an extra hop through Vercel and count against Hobby bandwidth. Kept as the fallback only.

---

## D-03 · Database on Neon Postgres, with our own nightly backups
*2026-11-06 · SPEC 3, 11.4*

**Decision.** Use **Neon** Postgres (free plan to start). Do **not** use
Render's free Postgres. Backups: a nightly GitHub Actions job runs
`pg_dump --format=custom`, encrypts it, and uploads it to a private R2 bucket
(`sewe-backups`), keeping 14 nightly and 8 weekly dumps. Restore is tested
once in M9 and after schema-heavy milestones.

**Free-tier limits, as checked on 2026-11-06:**

| | Neon Free | Supabase Free | Render Free Postgres |
|---|---|---|---|
| Storage | 1 GB per project (20 GB across all projects) | 500 MB database | 1 GB |
| Compute | 100 compute-unit-hours per project per month (≈ 400 h at 0.25 CU); suspends after 5 min idle, wakes on the next query | Shared | Shared |
| Inactivity | Compute suspends; data stays, project stays | **Project paused after 1 week of inactivity** | — |
| Lifetime | No expiry | No expiry | **Expires 30 days after creation; deleted after a 14-day grace period** |
| Backups | Short point-in-time restore window only | **No automatic backups on Free** | None |
| Over the limit | Writes that grow storage fail; no surprise bill | Read-only mode | — |

Sources: Neon's free-plan FAQ (updated 2026-10-01), Supabase's pricing page,
Render's free-tier docs and its 2024-05-20 changelog entry.

**Reason.** Render's free database deletes itself after 44 days, which is fatal
for an app holding a user's financial history. Between Neon and Supabase,
Neon has twice the storage and doesn't pause the project after a quiet week.
Its compute suspend costs only a short wake-up delay. Supabase is also a full
backend platform, and the spec already rejected "Supabase only" because it
hides the backend skills this project exists to show. Neither free tier gives
real backups, so the backup plan has to be our own. Keeping dumps in R2 also
means a provider problem can't take the backups down with the database.

**Rejected alternatives.**
- *Render free Postgres:* deleted after 30 + 14 days.
- *Supabase free:* pauses after 1 week idle (likely during exam weeks), 500 MB, no backups.
- *Rely on the provider's restore history as the backup:* too short on free plans, and it lives inside the same provider.
- *Paid Render Postgres:* ≈ $6/mo for what Neon gives free at this size.

---

## D-04 · Receipt images in Cloudflare R2, never on the API's disk
*2026-11-06 · SPEC 3, 5, 6.3, 7.4, 8*

**Decision.** Receipts go to a **private** Cloudflare R2 bucket
(S3-compatible, accessed with `boto3`) under `receipts/<user_id>/<uuid>.<ext>`.
The database stores only `object_key` (replacing `image_url`). The app gets
5-minute signed GET URLs from `GET /receipts/{id}/image-url`. Unconfirmed
drafts are deleted after 7 days. Account deletion removes the user's prefix.
Uploaded statements are also never kept on local disk.

**Reason.** Free and small hosts (including Render's free web service) have an
ephemeral filesystem: files written to local disk vanish on every restart,
deploy or spin-down. R2's free tier covers 10 GB-months of storage, 1 M write
operations and 10 M read operations per month, with **no egress fees**, so
showing images costs nothing. It speaks the S3 API, so the code and the skill
carry over to AWS S3. A private bucket plus short-lived signed URLs means a
leaked URL stops working within minutes.

**Rejected alternatives.**
- *Local disk:* data loss on restart.
- *Images as blobs in Postgres:* eats the 1 GB Neon limit and slows backups.
- *AWS S3:* same API but charges for egress, and its free tier is time-limited.
- *Public bucket:* anyone with a URL could see receipts forever.

---

## D-05 · M2 passkeys on web only; native passkeys move to M9
*2026-11-06 · SPEC 2, 6.2, 8, M2, M9*

> **Status (v1.2): amended by D-22.** Web passkeys stay in M2; native passkeys move out of V1 entirely, to V1.1.

**Decision.** In M2, passkeys work on **web only**. iOS and Android sign in
with password + TOTP. Native passkeys (Expo dev build,
`apple-app-site-association`, `assetlinks.json`) move to M9.

**Reason.** Native passkeys can't run in Expo Go. They need a custom dev build,
a native passkey module, and domain-association files served from the real
domain over HTTPS, and that domain only exists from M9 (D-02). Doing that in
M2 would block the whole auth milestone on deployment work. Web passkeys run
on `localhost` with nothing extra. Native users are still protected by TOTP
in the meantime.

**Rejected alternatives.**
- *All platforms in M2:* M2 blocked on M9 infrastructure, roughly +8–10 h in the hardest milestone.
- *Drop passkeys from V1:* they are a strong resume point and are already half-built by the end of M2.

---

## D-06 · Device = one browser session record; recovery path at the 3-device cap
*2026-11-06 · SPEC 5, 6.2, 8, 9, M2*

> **Status (v1.2): superseded by D-22.** The 3-device cap and `device_management` flow move to V1.1; V1 has an active-sessions list with Revoke.

**Decision.** On web, one device = one browser session record (`devices` row
plus its refresh session). At the cap of 3, a 4th login needs password **and**
TOTP or one unused recovery code. It then gets a `device_management` session,
which may only list and revoke devices. After revoking one, a full session is
issued. Revoking a device deletes its sessions and passkeys.

**Reason.** A browser has no stable hardware ID, and fingerprinting is
unreliable and privacy-hostile. So "device" has to mean the session record.
The side effect is that clearing cookies or opening a private window makes a
new device, which could lock a user out at the cap. Requiring a second factor
before showing the device list keeps an attacker with only the password from
kicking out the real user's devices. The restricted session scope keeps that
half-logged-in state from being able to read any financial data.

**Rejected alternatives.**
- *Hard refusal at the cap (v1.0 wording):* locks users out of their own data after a cookie wipe.
- *Auto-evict the oldest device:* an attacker with the password silently logs out the real user.
- *Browser fingerprinting:* unreliable, and contradicts "store the least data possible".
- *Recovery by email link only:* turns email into a bypass of TOTP.

---

## D-07 · AI chat uses tool calling; the model never computes totals
*2026-11-06 · SPEC 6.4, 7.3, 7.5, M7*

> **Status (v1.2): corrected by D-21.** The forced-`tool_choice` limit is model-specific (Sonnet 5.5 is affected; Haiku 5.5 is not), not "current Claude models" in general.

**Decision.** The chat model gets tools that wrap `services/reports.py`
(period summary, by category, trend, top merchants, subscriptions, category
list). It calls them, the backend runs them for the authenticated user, and
the model only phrases the results. Tool results include integer cents plus
a pre-formatted `display` string the model must quote. A grounding check
rejects any answer containing a money figure not in that turn's tool results.
Tools use `strict: true` with `tool_choice: auto`. Test: chat figures equal
the Reports screen to the cent.

**Reason.** Language models are good at choosing which numbers matter and
explaining them, and unreliable at arithmetic over many rows. With v1.0's
"compact summary" approach, the model would sometimes add up the wrong
numbers, or round, or invent one. Routing every number through the same
functions as the Reports screen means the two can't disagree. The `display`
string stops locale reformatting errors (`12.40` vs `12,40`). The grounding
check catches the remaining failure, a made-up number. Current Claude models
(Sonnet 5.5 included) return a 400 on forced `tool_choice` (`any`/`tool`),
so the spec uses `auto` and steers from the system prompt.

**Rejected alternatives.**
- *Precomputed summary in the prompt (v1.0):* the model still does arithmetic to combine figures, and the summary has to guess in advance which numbers a question needs.
- *Let the model write SQL:* a security hole (cross-user reads, injection) and hard to test.
- *Code-execution tool:* the model would need raw data, which breaks the privacy rules in 6.4.

---

## D-08 · User regex rules run on google-re2, max 200 characters
*2026-11-06 · SPEC 4, 5, 7.2, M4*

**Decision.** Compile user regex rules with `google-re2` (`import re2`),
never Python's `re`. Patterns are at most 200 characters. Invalid,
over-length or unsupported patterns are rejected at save time with HTTP 422
and a clear, translated error (`rule_pattern_invalid`,
`rule_pattern_too_long`, `rule_pattern_unsupported`).

**Reason.** Python's `re` uses backtracking, so a pattern like `(a+)+$`
against a long string can take exponential time and freeze the API worker
(ReDoS). RE2 guarantees linear-time matching by design, so no timeout hack
is needed. The cost is that RE2 doesn't support backreferences or
lookaround, which nobody needs to match a merchant name; the error message
says so. A length cap bounds memory and keeps rules readable. Checking at
save time means a bad rule never reaches the import pipeline.
*Verify in M4 that `google-re2` installs from a prebuilt wheel on Python 3.12
on the CI and Render images.*

**Rejected alternatives.**
- *Python `re` with a timeout:* `re` has no timeout. Running each match in a subprocess or thread to kill it is slow and complicated.
- *The `regex` package's `timeout=`:* works, but still backtracks, and a timeout limits the damage rather than preventing it.
- *No regex rules at all:* exact/contains cover most cases, but regex is in the v1.0 scope.

---

## D-09 · Mask person names in P2P transfer descriptions before any AI call
*2026-11-06 · SPEC 4, 6.4, 7.2, M4*

**Decision.** `services/masking.py` replaces person names in Zelle, Venmo and
Cash App descriptions with `[PERSON]` before **any** text goes to the AI.
The database keeps the original. User rules run on the unmasked text, on the
backend, before the AI step. The Settings privacy sentence now mentions
masking. A test asserts that no fixture person's name ever reaches the AI
mock.

**Reason.** Transfer lines like "Zelle payment to JANE DOE" carry the names of
third parties who never agreed to share data with an AI provider. The
category of a P2P transfer doesn't depend on the name ("Zelle to [PERSON]"
is clearly a transfer). Where the name *does* matter ("JANE DOE" means
"Mom"), the user's own rule already handles it locally, without the AI.
Pattern-based masking for known P2P formats is predictable and testable.

**Rejected alternatives.**
- *Send descriptions as-is (v1.0):* leaks third-party names.
- *NER/ML name detection on every description:* heavy dependency, unpredictable, and it would mask merchant names like "Dos Toros" too.
- *Skip AI for all P2P rows:* loses useful splits (transfer vs. rent paid by Zelle). Masking keeps the signal and drops the name.

---

## D-10 · Voice input is optional and feature-detected
*2026-11-06 · SPEC 2, 4, 7.5, 9, M7*

> **Status (v1.2): moved to V1.1 by D-22.** The design below still applies when voice is built.

**Decision.** Voice is optional. `lib/features.ts` checks for speech
recognition at runtime (`expo-speech-recognition` on native, Web Speech API
on web). If it's unsupported, the mic button is **hidden**, and text chat
works normally. Audio never reaches the server.

**Reason.** The Web Speech API is missing in Firefox and patchy elsewhere, and
`expo-speech-recognition` is a third-party native module that needs a dev
build (not Expo Go). A button that does nothing when tapped looks broken.
Hiding it is honest, and feature detection (instead of browser sniffing)
keeps working as support changes.

**Rejected alternatives.**
- *Disabled button with a tooltip:* clutter, and tooltips barely exist on touch screens.
- *Server-side transcription:* sends audio off-device, which breaks the V1 privacy rule and adds cost.
- *Drop voice:* it's cheap once feature-detected and demos well.

---

## D-11 · Add a monthly cost table
*2026-11-06 · SPEC 11.5*

> **Status (v1.2): updated in SPEC 11.5.** The domain is already owned, so the free setup is ≈ $2.30/month.

**Decision.** Section 11.5 lists monthly costs for two setups. The
**free-tier setup is ≈ $3.30/mo** (domain + AI). The **small paid setup is
≈ $10.30/mo** (adds Render Starter at $7 for an always-on API). The AI key's
spend cap is set at $10/mo. Recommendation: develop on free and move the API
to Starter once anyone besides Jonathan uses it.

**Prices used (2026-11-06):** Claude Haiku 5.5 $0.10 input / $0.50 output per
million tokens (prompts ≤ 100K tokens); Claude Sonnet 5.5 $2 / $10. Render
Starter $7/mo, Hobby workspace $0. Render free web services sleep after
15 min idle, about 1 min to wake. Neon free $0 (D-03). R2 free tier
(D-04). Vercel Hobby $0, personal non-commercial use only. Domain ≈ $10–15/yr.
AI usage assumed: ~300 transactions, 100 chat questions, 30 receipts per month.

**Reason.** Free tiers have catches (cold starts, non-commercial clauses,
deletion policies). Writing the costs down turns "free hosting" into a
choice with known trade-offs, and the AI line shows that Sonnet chat, not
categorization, is what costs money.

**Rejected alternatives.**
- *All-free with no table:* hides the cold start, which is the biggest UX cost.
- *Everything paid from day one (≈ $30+/mo with Vercel Pro):* nothing to pay for yet.

---

## D-12 · Re-estimate the timeline: ≈ 162 h ≈ 8 weeks
*2026-11-06 · SPEC 10*

> **Status (v1.2): superseded by D-23** (≈ 118 h ≈ 6 weeks after the V1 cuts).

**Decision.** Each milestone is re-estimated for a beginner in TypeScript,
React Native and FastAPI, working 20 h/week. Build 106 h + learning 24 h +
25% buffer = **≈ 162 h ≈ 8 weeks**, realistic range 7–10 weeks (v1.0 said
40 h).

**Reason.** The v1.0 estimate assumed someone fluent in the stack. A beginner
loses time to toolchain setup (Docker, Expo, CI), to reading unfamiliar code
before approving it, and to debugging the parts that touch outside systems:
WebAuthn, cookies and CORS, EAS builds, store accounts. The v1.1 patches also
add scope: the device-cap flow, the grounding check, R2, masking, backups,
native passkeys in M9. And learning time (LEARN.md, rewrite exercises) is
real work that the old plan didn't count. A 25% buffer is standard for a
first project on a new stack.

**Rejected alternatives.**
- *Keep 40 h:* sets up every milestone to "fail" its estimate, which hurts motivation and planning.
- *Cut scope to fit 40 h:* not requested. If time is tight, the cheapest cuts are PDF import (stretch), voice, and native passkeys (could slip past V1).

---

## D-13 · LEARN.md sections and one rewrite-yourself function per milestone
*2026-11-06 · SPEC 1, 4, 10, 11.1, 12*

> **Status (v1.2): amended by D-24.** `docs/explain/` is dropped; LEARN.md sections are about one screen; M8's exercise changes because gamification was cut.

**Decision.** Each milestone adds (1) a `LEARN.md` section at the repo root
with a plain-English description of every key file, and (2) one key function
that Jonathan rewrites himself in `exercises/M<n>/`, graded by the same tests
as the real function. The functions are listed in SPEC 12.3. The "file by
file" part of `docs/explain/M<n>.md` moves into `LEARN.md` so the two don't
repeat each other.

**Reason.** Reading code you didn't write feels like understanding until you
try to write it. Rewriting one important function per milestone, against
tests that already exist, is active recall with instant feedback. LEARN.md is
the quick map ("what is this file for?"); `explain/` stays the deep
walkthrough. Each function was picked because it is central to its milestone,
small enough to rewrite in an hour or two, and fully testable without a
network.

**Rejected alternatives.**
- *Put everything in `explain/M<n>.md`:* a long file per milestone with no single map of the repo.
- *Rewrite whole files:* too big; becomes copy-paste.
- *Exercises without tests:* no way to know if the rewrite is right.

---

## D-14 · Supporting details added while applying D-01 to D-13
*2026-11-06*

These were not in the patch list. Each one is needed to make a patch work or
was a gap the patch exposed. They are listed so nothing changed silently.

| Addition | Needed by |
|---|---|
| `recovery_codes` table; `/auth/recovery/verify` and `/regenerate` endpoints | D-06 (recovery code at cap) |
| `sessions.scope` (`full` / `device_management`); device-limit screen | D-06 |
| `devices.kind`, `user_agent_summary`; `passkeys.transports` | D-05, D-06 |
| Reusing a rotated refresh token revokes that device's session family | D-02 (standard rotation safety; M2 test already covered reuse) |
| `bank_csv_mappings` table | v1.0 7.1 said "remember the mapping per bank" but had no table |
| `imports.imported_count`, `skipped_duplicate_count` | D-01 report |
| `user_settings.theme` gains `system` | v1.0 7.6 offered "follow system" but the column had only dark/light |
| `GET /receipts/{id}/image-url`; 7-day draft cleanup; `storage.py` | D-04 |
| Env vars `WEBAUTHN_ORIGIN`, `COOKIE_SECURE`, `R2_*` | D-02, D-04 |
| `ai/chat_tools.py`, `services/masking.py`, `services/dedupe.py`, `lib/features.ts` | D-07, D-09, D-01, D-10 |
| App-store reviewers need a TOTP-capable demo account | D-05 (no passkeys on native until M9) + v1.0 TOTP rule |
| Architecture diagram redrawn as text | v1.0 diagram was an image in the PDF |

---

# v1.2 decisions (Jonathan's answers, V1 cuts, security fixes)

## D-15 · Hosts under `jonathansewe.com`; passkeys scoped to the app
*2026-11-06 · Q1 · SPEC 1, 3, 6.1, 9, 11.3*

**Decision.** `jonathansewe.com` is the resume site (Netlify, not in this repo);
`finance.jonathansewe.com` is the SEWE Finance web app (Vercel);
`api.finance.jonathansewe.com` is the API (Render). DNS is on Cloudflare.
`WEBAUTHN_RP_ID=finance.jonathansewe.com`. Every `app.<domain>` /
`api.<domain>` placeholder is replaced.

**Reason.** One domain shared across projects is cheaper and builds one
personal brand. Setting the RP ID to the app's own host (not the root) means
a passkey made here can only ever be used by SEWE Finance; no other project
on `jonathansewe.com` can request it. Nesting the API under `finance.`
groups the app's hosts and keeps `api.jonathansewe.com` free for other uses.

**Rejected alternatives.**
- *RP ID = `jonathansewe.com`:* any current or future subdomain could use SEWE passkeys.
- *A separate domain just for SEWE:* another yearly fee and DNS zone for no security gain over the Origin check (D-16).

---

## D-16 · Check the `Origin` header on refresh and every state-changing request
*2026-11-06 · security fix 1 · SPEC 6.1, 8, M2*

**Decision.** Middleware in `security/origin.py` checks `POST /auth/refresh`
and every `POST`, `PATCH`, `PUT` and `DELETE`. A present `Origin` must exactly
match `ALLOWED_ORIGINS` (prod: only `https://finance.jonathansewe.com`), or the
request gets 403 `origin_not_allowed`. A **missing** `Origin` is accepted only
when the request has **no cookies** and authenticates with a Bearer token or
a body refresh token (a native client). Safe methods are not checked.

**Reason.** "Same site" means same registrable domain, and every
`*.jonathansewe.com` host shares one. So `SameSite=Strict` stops `evil.com`
but not the resume site, or a future side project with an XSS bug: a page
there could make the browser POST to `/auth/refresh` *with* the cookie. The
`Origin` header names the exact scheme + host + port that started the
request. Browsers set it themselves, and page scripts can't forge it, so an
exact match is a precise allowlist. The missing-Origin rule follows from
what CSRF needs: an attacker needs the victim's *ambient* credentials
(cookies). A request with no Origin and no cookies can't be a browser-driven
CSRF, so native apps work without weakening anything.

**Rejected alternatives.**
- *Rely on SameSite alone (v1.1):* no protection between Jonathan's own subdomains.
- *CSRF tokens (double-submit):* more code and state, for protection the Origin check already gives on modern browsers.
- *Reject every missing Origin:* breaks the Expo native client in development.
- *Check only `/auth/refresh`:* that's the only cookie-authenticated route today, but checking all unsafe methods is cheap and protects any cookie-based route added later.

---

## D-17 · Never set a cookie `Domain` attribute; a test enforces it
*2026-11-06 · security fix 2 · SPEC 6.1, M2*

**Decision.** No cookie the API sets ever carries `Domain=`. A test collects
every `Set-Cookie` header from the auth flows (login, refresh, logout) and
fails if any contains `domain=` (case-insensitive).

**Reason.** Without `Domain`, a cookie is *host-only*: the browser returns it
only to `api.finance.jonathansewe.com`. With `Domain=jonathansewe.com`, the
browser sends it to **every** subdomain, including the Netlify resume site,
and any of them could also overwrite it. That would undo D-15's isolation.
It's a one-word mistake that is easy to make (many tutorials set `Domain`
"so it works across subdomains"), so a test is the right guard.

**Rejected alternatives.** *Code review only:* the mistake is invisible in a diff
unless you know to look for it.

---

## D-18 · Logout revokes the session by the `sid` claim in the access token
*2026-11-06 · security fix 3 · SPEC 5, 6.2, 8, M2*

**Decision.** Access JWTs carry `sid`, the `sessions` row id. `POST /auth/logout`
requires the access token, sets `revoked_at` on the row named by `sid`, and
returns `Set-Cookie: refresh_token=; Max-Age=0; Path=/api/v1/auth/refresh`.
Every authenticated request checks that its `sid` isn't revoked.

**Reason.** The refresh cookie is scoped to `Path=/api/v1/auth/refresh`, so the
browser never sends it to `/auth/logout`, and the server can't identify the
session from the cookie there. The access token *is* sent, so it carries
the session id. A response can still clear the cookie, because a
`Set-Cookie` may name any path on its own host. Checking `sid` on every
request makes logout and "Revoke" take effect immediately instead of when
the 15-minute access token expires. The cost is one indexed lookup per
request.

**Rejected alternatives.**
- *Widen the cookie path to `/api/v1/auth`:* the long-lived credential would then be sent to more endpoints than needed.
- *Logout only deletes the cookie client-side:* the refresh token stays valid on the server for 30 days.
- *Purely stateless JWTs (no `sid` check):* a revoked session keeps working for up to 15 minutes.

---

## D-19 · Lock each account to its first import format
*2026-11-06 · security fix 4 · SPEC 5, 5.1, 7.1, 8, M3*

**Decision.** `accounts.import_format` (`csv` or `ofx`; QFX counts as `ofx`) is
set by the first import. An import in the other format is refused at
preview with 409 `account_format_locked` and a translated message.

**Reason.** Dedupe Rule A hashes the FITID and Rule B hashes the row's
content, so the same real transaction gets two different hashes. An OFX
import followed by an overlapping CSV import would duplicate every
overlapping row, and the unique constraint can't catch it. A hard lock is
simple and makes the bug impossible. A warning would be clicked through,
and the result (doubled totals) is silent and hard to undo.

**Rejected alternatives.**
- *Warn before importing:* users click "continue"; the damage is silent.
- *Cross-format matching (FITID row ↔ content row):* fuzzy, and a wrong match loses real transactions.
- *One hash rule for both formats (always Rule B):* throws away FITID, the most reliable key for OFX.

---

## D-20 · Backups ping an external heartbeat; alert after 48 h without one
*2026-11-06 · security fix 5 · SPEC 4, 11.4, M9*

**Decision.** The nightly backup workflow's last step, which runs only after a
successful upload, pings a Healthchecks.io check (period 1 day, grace 1
day). If 48 hours pass without a ping, Healthchecks.io emails Jonathan. The
ping URL is the repo secret `HEALTHCHECK_BACKUP_URL`.

**Reason.** GitHub's docs say that in a public repository, scheduled workflows
are automatically disabled after 60 days without repository activity, and
this repo is public. Backups would then stop with nothing visibly broken. A
"dead man's switch" alerts on the *absence* of a success signal, so one
alert covers every failure: workflow disabled, dump error, R2 outage,
expired secret. It must live outside GitHub, because a GitHub-scheduled
checker would be disabled by the same rule. Healthchecks.io's free Hobbyist
plan (20 checks) is enough.

**Rejected alternatives.**
- *A second GitHub scheduled workflow that checks for recent backups:* disabled by the same 60-day rule.
- *A keep-alive action that makes empty commits:* noisy history, and it only covers the inactivity cause, not a failing dump.
- *The API checks backup age on `/health`:* the free Render instance sleeps, so nobody would be calling it.

---

## D-21 · Correct D-07: which models reject forced `tool_choice`
*2026-11-06 · security fix 6 · SPEC 7.2, 7.5*

**Decision.** D-07's wording "current Claude models reject `tool_choice`
`any`/`tool`" was too broad. It is corrected as follows:

- The restriction is **model-specific, not caused by thinking.** Claude Opus 5.5, Claude Sonnet 5.5, Claude Fable 5.1 and Claude Mythos 5.1 reject `any` and `tool` with a 400 regardless of thinking settings.
- Separately, on **any** model, manual extended thinking (`thinking: {type: "enabled"}`) blocks forced tool use.
- Claude Haiku 5.5, our `AI_MODEL_FAST`, **accepts** forced tool use (with thinking on, a forced call skips thinking).

For SEWE: the chat model (Sonnet 5.5) keeps `tool_choice: auto` +
`strict: true` + a prompt instruction + a check-and-retry when no tool was
called. Categorization doesn't need tools: it uses structured outputs
(`output_config.format`), which works on every model and removes most
invalid-JSON retries.

**Sources (official Anthropic docs, fetched 2026-11-06):**

- Define tools → "Forcing tool use", <https://platform.claude.com/docs/en/agents-and-tools/tool-use/define-tools>:
  > "Not every model and setting supports forced tool use. Where it isn't supported, `tool_choice: {"type": "any"}` and `tool_choice: {"type": "tool", "name": "..."}` fail, whereas `tool_choice: {"type": "auto"}` (the default) and `tool_choice: {"type": "none"}` still work"

  Its table, row 1: "Manual extended thinking (`thinking: {type: "enabled"}`) — `any` and `tool` are not supported and result in an error … Adaptive thinking itself doesn't block forced tool use (models with thinking on by default, such as Claude Opus 5 and Claude Haiku 5.5, accept it, but a forced call skips thinking …); the models in the next row reject forced tool use regardless of thinking settings"

  Row 2: "Claude Opus 5.5, Claude Sonnet 5.5, Claude Fable 5.1, and Claude Mythos 5.1 — `any` and `tool` return a 400 error"
- Claude Sonnet 5.5 migration guide → "Forced tool use is not supported", <https://platform.claude.com/docs/en/models/sonnet-5-5/migration-guide>:
  > "Every earlier model on this page accepts a `tool_choice` of type `any` or `tool`. Claude Sonnet 5.5 rejects both with a 400 error, including on the token counting endpoint: `tool_choice: type "tool" and "any" are not supported for this model.`"

**Reason.** The original claim would have been wrong for Haiku 5.5. If someone
later sets `AI_MODEL_SMART` to a model that does accept forced tool use,
`auto` + check-and-retry still works, so the chat design doesn't depend on
which model is configured.

**Rejected alternatives.** *Keep D-07's wording:* it states a false general rule.

---

## D-22 · Cut V1 to ship faster; move the cut items to V1.1
*2026-11-06 · Jonathan's cut list · SPEC 2, 5, 6.2, 7, 8, 9, 13*

**Decision.** Moved to V1.1 (SPEC 13): native passkeys, EAS builds, app
stores, voice input, PDF import, gamification (XP, streaks, badges), and the
3-device cap with its `device_management` flow. V1 keeps the web deploy
(M9) and replaces the device cap with an **active-sessions list with
Revoke**. Removed from the schema: `devices`, `xp_events`, `sessions.scope`.

**Reason.** Jonathan's goal is to ship as fast as possible. Every cut item is
either native-only (V1 ships to the web), optional (voice, PDF), or
engagement polish (gamification). The device cap's lock-out risk needed a
whole recovery flow. A sessions list with Revoke gives the same visibility
and control for a fraction of the code. Nothing designed is lost: SPEC 13
keeps the notes, and D-05, D-06 and D-10 still describe how to build them.

**Rejected alternatives.** *Keep everything and work longer weeks:* not the goal.

---

## D-23 · Re-estimate after the cuts: ≈ 118 h ≈ 6 weeks
*2026-11-06 · SPEC 10*

**Decision.** Build 85 h + learning 13 h + 20% buffer = **≈ 118 h ≈ 6 weeks at
20 h/week** (range 5–7). It was 162 h ≈ 8 weeks in v1.1.

**Reason.** Cut from build time: native passkeys and EAS (≈ 7 h in M9), the
device-cap flow (≈ 3 h in M2), voice (≈ 2 h), PDF import (≈ 3 h), gamification
(≈ 4 h). Added: the Origin middleware, cookie test, `sid` revocation, format
lock and heartbeat (≈ 4 h in total). Learning time roughly halves with the
shorter teaching format (D-24). The buffer drops from 25% to 20% because the
riskiest outside-system work (store accounts, native builds) is gone.

**Rejected alternatives.** *Keep the 25% buffer:* there is less outside-system risk left to cover.

---

## D-24 · Shorter teaching: one-screen LEARN.md section + one exercise
*2026-11-06 · SPEC 1, 4, 10, 12*

**Decision.** Each milestone adds a LEARN.md section of about one screen (what
was built, one line per key file, up to 3 new concepts, commands, one "try
it") and one rewrite exercise with a ≤ 20-line README. `docs/explain/` is
dropped. CI also runs each exercise's reference solution against its tests.
M8's exercise becomes `build_export_bundle` because gamification (the old
`compute_progress`) is cut.

**Reason.** The request was to keep the teaching but keep it short. One place
to read per milestone (LEARN.md) is quicker than two overlapping documents.
Running reference solutions in CI proves the exercise tests are correct, so
a failing test always means the rewrite needs work, never that the test is
broken.

**Rejected alternatives.** *Keep `explain/M<n>.md`:* overlaps LEARN.md and costs about 1–2 h per milestone.

---

## D-25 · Email through Resend, behind `services/email.py`
*2026-11-06 · Q6 · SPEC 3, 4, 6.2, 11.3, 11.5, M2, M9*

**Decision.** `services/email.py` defines an `EmailSender` interface
(`send(to, subject, text, html=None)`) with two implementations:
`ConsoleEmailSender` (local dev and tests; prints the message) and
`ResendEmailSender` (prod). `EMAIL_PROVIDER` picks one. Mail is sent from
`jonathansewe.com`, shared across projects. Resend free tier as given by
Jonathan: 3,000 emails/month, 100/day, 1 domain. Amazon SES can be added
later as a third implementation without touching callers.

**Reason.** An interface keeps vendor code in one file, so a switch to SES
is one new class plus one env var. The console sender means local
development and CI never need a real key and never send real email. 100
emails/day is plenty for verification codes at V1 scale, but the limit is
shared with Jonathan's other projects, so signup-code sending is
rate-limited (6.2). DNS work for `jonathansewe.com` (SPF/DKIM) happens in M9.

**Rejected alternatives.**
- *Call Resend directly from routers:* vendor lock-in spread across files.
- *SMTP via a personal mailbox:* poor deliverability, credentials in env.

---

## D-26 · P1 rules reworded honestly; legacy sample data is invented
*2026-11-06 · Q3, Q4 · SPEC 3, 7.2, M1, M4*

**Decision.** The spec no longer says built-in rules are "ported from P1". They
are written new in M4, seeded from P1's sample merchant → category pairs.
`transactions.csv` stays in `legacy/`, and `legacy/README.md` states that its
data is invented.

**Reason.** P1 summed a hand-filled `category` column and had no rules to
port. An honest spec avoids a builder hunting for code that doesn't exist.
Labelling the sample data as invented answers the obvious question from
anyone reading a public repo of a finance app.

**Rejected alternatives.** *Rewrite git history to remove the CSV:* unnecessary, since the data is invented.

---

## D-27 · Masking also covers PayPal, Apple Cash and "TRANSFER TO/FROM <name>"
*2026-11-06 · Q10 · SPEC 6.4, M4*

**Decision.** Added patterns: `PAYPAL *<name>` (with an allowlist of merchants,
for example `NETFLIX`, kept unmasked), `APPLE CASH SENT MONEY TO/RECEIVED FROM
<name>`, and generic `TRANSFER TO/FROM <name>` (skipped when what follows is
an account reference such as `SAVINGS ...1234`).

**Reason.** These are the next most common places a third party's name
appears in a US statement. PayPal is the tricky one because it carries both
people and merchants, so a small allowlist keeps merchant names that
categorization needs. Account-reference detection keeps "transfer to
savings" categorizable as a transfer.

**Rejected alternatives.** *Mask everything after `PAYPAL *`:* would hide merchants and hurt categorization.

---

## D-28 · Link the design canvas; the spec wins where they differ
*2026-11-06 · Q5 · SPEC 9*

**Decision.** SPEC 9 links the canvas (Final V1 artboard). Tokens missing from
the v1.1 table were added from the canvas: `field`, `fieldLine`,
`accentText`, `heroSub`, `heroTile`, `frame`, `frameLine`, `islandLine`,
`islandText`. Header and island sizes were also taken from it. Canvas
elements for features cut from V1 (level pill, streak/XP card, "+20 XP",
mic, PDF, "Trusted devices 1 of 3") are omitted. The canvas's
"Two-factor (SMS + email)" is relabelled "Authenticator app (TOTP)" to
match the real security model.

**Reason.** The canvas was drawn before the V1 cuts and before TOTP was chosen.
Building cut features because they appear in a mockup would undo D-22.

**Rejected alternatives.** *Edit the canvas instead:* not requested; the spec is the source of truth for the build.

---

## D-29 · Stay non-commercial on Vercel Hobby; live-model eval approved
*2026-11-06 · Q7, Q9 · SPEC 3, 10 (M7)*

**Decision.** SEWE Finance is not commercial for now, so Vercel Hobby is fine.
If that changes, budget Vercel Pro. The manual live-model eval in M7 (about
20 questions, under $1 at Sonnet 5.5 prices) is approved.

**Reason.** Hobby's terms allow personal non-commercial use only. The eval is
the only way to check that the real model, not a recording, quotes Reports
numbers correctly.

**Rejected alternatives.** *Vercel Pro now:* $20/month for no benefit yet.

---

## D-30 · Push rights and branch workflow
*2026-11-06 · Q8 · SPEC 1*

**Decision.** Work happens on branches with pull requests. This session *can*
push to `main` (it has push and admin permission, and `main` has no branch
protection), but it won't. Recommendation for Jonathan: turn on branch
protection for `main` (require a PR and green CI).

**Finding to confirm:** on 2026-11-06 GitHub's API still reported the repo as
`jonathansewe/expense-categorizer`, and `jonathansewe/sewe-finance` was not
found. The rename may not have been saved. The spec uses the intended
name, `sewe-finance`.

**Reason.** PRs give Jonathan a review gate at every milestone, and CI must be
green before merge. Branch protection makes that a rule instead of a habit.

**Rejected alternatives.** *Push straight to `main`:* no review gate, and CI runs only after the fact.

---

# M1 build decisions

## D-31 · M1 toolchain choices
*2026-11-06 · M1*

**Decision.**
- **Python deps with `uv`** (`pyproject.toml` + `uv.lock`), Python 3.12 pinned in `api/.python-version`.
- **API image installs uv from PyPI** (`pip install uv==<version>`) instead of copying it from `ghcr.io`.
- **Expo SDK 58**, Expo Router, **web output `single`** (one static `index.html` + JS bundle).
- **ESLint** with `eslint-config-expo`, warnings fail the build (`--max-warnings 0`).
- **Jest projects:** `app` (component and unit tests) and `exercises` (`SOLUTION=reference` in CI).
- **Theme and language saved on the device** with AsyncStorage until accounts exist (M2 moves them to `user_settings`).
- **A device that reports no color scheme gets light** (`resolveTheme`).

**Reason.** uv gives a lock file and fast, reproducible installs with one tool.
Installing uv from PyPI works through more networks and proxies than
ghcr.io (this build environment blocks ghcr.io). `single` output is the
simplest thing to host on Vercel (one rewrite to `index.html`) and avoids
pre-render/hydration mismatches with device-local preferences. Failing on
warnings keeps the lint output at zero, so new warnings get noticed.
Light is the browser default when no preference is reported.

**Rejected alternatives.**
- *pip + requirements.txt:* no lock file of the whole dependency tree by default.
- *Web output `static` (pre-rendered pages):* each page would first render with default preferences, then flash to the saved theme.
- *Fonts from the system only:* doesn't match the design (Space Grotesk headings).

## D-32 · Template files removed from the Expo scaffold
*2026-11-06 · M1*

**Decision.** Removed what `create-expo-app` generated beyond the app itself:
`AGENTS.md` (AI-assistant notes saying routes live in `src/app/`, which
contradicts SPEC 4), `.claude/settings.json` (it enabled a third-party
assistant plugin), and Expo's template `LICENSE`.

**Reason.** The repo's layout is set by the spec, assistant configuration is
Jonathan's call, and a license should be chosen on purpose rather than
inherited from a template.

**Rejected alternatives.** *Keep them:* conflicting instructions in the repo.

---

# M2 build decisions

D-33 to D-43 were agreed with Jonathan before coding (2026-11-11). D-44 to
D-54 are judgment calls made while building M2.

## D-33 · No session links in commits or pull requests
*2026-11-11 · M2*

**Decision.** The first M2 commit adds `.claude/settings.json` with
`{"attribution": {"sessionUrl": false}}`. Commits end with only the
`Co-Authored-By` trailer; PR bodies with only the "Generated with Claude
Code" line. No claude.ai session links anywhere.

**Reason.** Jonathan's call: session links are private working history, and
the repo is public. This file is unrelated to the scaffold's
`app/.claude/settings.json` removed in D-32 (that one enabled a third-party
plugin).

**Rejected alternative.** *Rely on remembering:* a setting can't forget.

## D-34 · Refresh rotation with a 20-second grace period
*2026-11-11 · SPEC 6.2 item 5 · `security/sessions.py`*

**Decision.** The next refresh secret is derived, not random:
`next = HMAC(key, session_id ‖ current_secret)`. If the immediately previous
secret is presented within 20 s of its rotation, the API answers with the
**same** next refresh token (and a fresh access token) and revokes nothing.
Rotation is a conditional `UPDATE … WHERE refresh_token_hash = :old`, so two
simultaneous rotations can't fork the chain; the loser falls into the grace
path.

**Reason.** On the web the refresh cookie is shared by every tab. Two tabs
reloading together both send the same cookie; serializing inside one tab's
JavaScript can't stop that. Without grace, the second request looks like
token reuse and logs the user out. Deriving the next secret means the server
can hand out the same token again without ever storing a secret in plain
text. 20 s covers slow networks; anything later is treated as reuse.

**Rejected alternatives.**
- *Revoke on any reuse (strict rotation):* random logouts with two tabs open.
- *Store the next secret encrypted for 20 s:* more state, and a readable secret at rest.
- *No rotation:* a stolen refresh token would work for 30 days.

## D-35 · Reuse detection only for secrets we really issued
*2026-11-11 · SPEC 6.2 item 5*

**Decision.** Each rotation writes the old secret's hash to
`refresh_token_history`. A presented secret that matches a history row
(outside the grace window) revokes the session: 401 `refresh_reused`. A
secret that matches nothing: 401 `refresh_invalid`, and the session lives on.

**Reason.** Reuse of a real, rotated-out token means two parties hold it:
one of them is a thief, so killing the session is right. A secret we never
issued proves nothing except that someone knows a session id; revoking for
that would let anyone log a user out.

**Rejected alternative.** *Revoke on any mismatch (the first draft):* a cheap logout attack.

## D-36 · Client IP only from a trusted proxy
*2026-11-11 · SPEC 6.2 item 7 · `security/rate_limit.py`, `Dockerfile`, `config.py`*

**Decision.** uvicorn runs with `--proxy-headers`; it trusts
`X-Forwarded-For` only from peers in `FORWARDED_ALLOW_IPS` and then takes
the right-most untrusted entry. The rate limiter reads only
`request.client.host`, never the header. In production the API **refuses to
start** if `FORWARDED_ALLOW_IPS` is still `127.0.0.1` (or uvicorn's
`127.0.0.1,::1`, or empty), and also if it is `*`.

**Reason.** Any client can write `X-Forwarded-For`, so reading it directly
lets an attacker pick a new IP per request and dodge the per-IP limit.
Behind Render's proxy with `127.0.0.1`, every request would come from the
proxy's IP, and one shared per-IP limit would lock out all users together
(Jonathan's addition). With `*`, every hop is trusted, so uvicorn would take
the left-most entry: the one the client wrote.

**Open for M9.** The right value on Render depends on how its proxy reaches
the container and builds `X-Forwarded-For`; check Render's docs then. The
per-account limit doesn't depend on the IP, so password guessing stays capped.

**Rejected alternative.** *Warn instead of refusing to start:* a log line is easy to miss; a failed deploy isn't.

## D-37 · Constant-time comparisons for every secret
*2026-11-11 · `security/hashing.py`*

**Decision.** `hmac.compare_digest` for TOTP codes, email-code hashes,
recovery-code hashes and refresh-secret hashes. Recovery codes: load the
user's unused hashes and compare against each, so a hash is never used as a
SQL lookup key. TOTP checks all steps in the window even after a match.

**Reason.** `==` stops at the first different byte, and response time can
leak how much of a guess was right.

## D-38 · Login doesn't reveal which emails have accounts
*2026-11-11 · `routers/auth.py`*

**Decision.** An unknown email still runs argon2 against a fixed dummy hash.
`email_not_verified` is returned only after the password is verified; a
wrong password on an unverified account gets `invalid_credentials`, like any
other wrong password.

**Reason.** Skipping argon2 for unknown emails makes them answer ~50 ms
faster: a timing oracle for "does this person use SEWE?". Saying "not
verified" before checking the password would be a direct oracle.

## D-39 · JWT algorithm pinned, purposes kept apart
*2026-11-11 · `security/tokens.py`*

**Decision.** Decoding allows only HS256 and requires `exp`, `iat`, `sub`
and `purpose` (plus `sid` for access tokens). `purpose` is `access` or
`mfa`; each endpoint accepts exactly one.

**Reason.** Trusting the token's own `alg` header allows `none` and
algorithm-confusion attacks. Without `purpose`, the 5-minute MFA token
(issued after only the password) would work as an access token and skip TOTP.

## D-40 · Passkeys require user verification
*2026-11-11 · `routers/passkeys.py`*

**Decision.** `userVerification: "required"` in registration and
authentication options, and `require_user_verification=True` in both
verify calls. Registration also requires a discoverable credential, so
sign-in needs no email first.

**Reason.** A passkey sign-in replaces password + TOTP, so it must prove
two factors: the device (something you have) unlocked by biometrics or PIN
(something you are or know). Without UV, a stolen unlocked security key
alone would be enough.

## D-41 · Single-use by conditional UPDATE
*2026-11-11*

**Decision.** TOTP replay guard:
`UPDATE users SET totp_last_used_step = :step WHERE id = :id AND
(totp_last_used_step IS NULL OR totp_last_used_step < :step)`; 0 rows →
reject. The same pattern consumes recovery codes (`WHERE used_at IS NULL`),
counts email-code attempts (`WHERE attempts < 5`), uses passkey challenges
and rotates refresh tokens.

**Reason.** "Read, check, then write" lets two simultaneous requests both
pass the check. A conditional UPDATE makes the database decide: only one
can change the row. A test fires two requests with one TOTP code at once.

## D-42 · Email codes stored as keyed hashes
*2026-11-11 · `security/codes.py`, `security/hashing.py`*

**Decision.** `code_hash = HMAC-SHA256(key, user_id ‖ code)`, with the key
derived by HKDF from `DATA_ENCRYPTION_KEY` (one sub-key per purpose).

**Reason.** There are only 1,000,000 six-digit codes, so a plain SHA-256
from a leaked database is reversed in milliseconds. A keyed hash can't be
brute-forced without the server key.

**Rejected alternative.** *argon2 for codes:* slow on purpose, which a 10-minute code doesn't need once it's keyed.

## D-43 · Refresh cookie attributes, tested on every flow
*2026-11-11 · SPEC 6.1 · `security/cookies.py`, `tests/test_cookies.py`*

**Decision.** `refresh_token`: `HttpOnly; Secure; SameSite=Strict;
Path=/api/v1/auth/refresh`, never `Domain` (confirmed by Jonathan:
`/api/v1/auth/refresh`, as SPEC 6.1 and D-18 say). The test checks every
attribute on every Set-Cookie from verify-email, login, totp/verify,
recovery/verify, passkey login, refresh (success and failure), logout and
self-revoke.

**SameSite check.** Production app and API share `jonathansewe.com`, so
they are same-site and `Strict` works. Local `localhost:8081` ↔
`localhost:8000` is same-site too. Vercel previews are cross-site but go
through the `/api` rewrite (same origin). No problem found.

## D-44 · Login with TOTP returns an MFA token first
*2026-11-11 · SPEC 6.2, 8*

**Decision.** Password OK and TOTP on → `{"mfa_required": true,
"mfa_token": ...}` (5-minute JWT, `purpose=mfa`); `/auth/totp/verify` or
`/auth/recovery/verify` with that token then starts the session. Without
TOTP, the session starts at once, but `require_totp` blocks bank-data
routes. `/auth/totp/verify` without `mfa_token` (and with a Bearer token)
confirms setup instead. The app keeps the MFA token in memory, never in the
URL.

**Reason.** The spec's endpoint list has one `totp/verify`; these are its
two natural jobs. No half-signed-in session row exists before the second
factor.

## D-45 · Repeat signups resend the code; answers never differ
*2026-11-11 · `routers/auth.py`*

**Decision.** `/signup` always answers 202 `verification_sent`. For a new or
unverified email it (re)sends a code and replaces the password; for a
verified email it does nothing. There is no separate "resend" endpoint.
Codes per email are capped at 3 per hour (Resend's free tier is shared).

**Reason.** Different answers would reveal registered emails. Replacing the
password of an unverified account stops a stranger from pre-registering
someone else's email: whoever reads the inbox decides. Known limit: an
expired code answers `code_expired`, which shows a signup is pending.

## D-46 · A verified email signs you in
*2026-11-11*

**Decision.** A correct `/verify-email` code starts a session, so the user
goes straight to TOTP setup without typing the password again.

**Reason.** The code proves inbox access, and the password was set seconds
ago in the same flow.

## D-47 · Schema and endpoints added beyond SPEC 5 and 8
*2026-11-11*

| Addition | Why |
|---|---|
| `users.totp_enabled_at` | TOTP is "on" only after a code confirms setup |
| `users.totp_last_used_step` | Replay guard (D-41) |
| `refresh_token_history` | Reuse detection (D-35) |
| `sessions.rotated_at` | Grace window (D-34) |
| `email_verification_codes` | 10-minute codes, 5 tries, hashed (D-42) |
| `webauthn_challenges` | One-time passkey challenges |
| `GET /me` | The app must know after a reload whether TOTP is on and a passkey exists |
| `GET/PATCH /settings` (theme, language) | SPEC 9: saved to `user_settings` from M2 |

## D-48 · Recovery codes: 10 × 60 bits, keyed hashes
*2026-11-11 · `security/codes.py`*

**Decision.** 12 characters from Crockford base32 (no i, l, o, u),
shown as `xxxx-xxxx-xxxx`; input ignores case, spaces and dashes. Stored as
HMAC-SHA256 bound to the user id. Regenerating needs a current TOTP code.

**Reason.** 60 random bits plus rate limits make guessing hopeless, so a
fast keyed hash is enough; argon2 × 10 per attempt would be slow for no
gain. A TOTP code for regeneration means a stolen access token alone can't
mint new codes.

## D-49 · In-memory rate limiter
*2026-11-11 · `security/rate_limit.py`*

**Decision.** A sliding window in the API process: 5 per minute per IP and
per account on login, verify-email, TOTP, recovery and passkey sign-in;
429 `rate_limited` with `Retry-After`.

**Reason.** One Render instance runs one process, so in-memory counters are
correct and need no Redis. Known limit: they reset on restart and aren't
shared between workers. Move them to Postgres or Redis before scaling out.

## D-50 · Log events, never secrets or addresses
*2026-11-11 · SPEC 6.3*

**Decision.** Auth code logs event names only (`login.failed`,
`refresh.failed`, `origin.rejected`...): no emails, codes, tokens or header
values. Validation errors name the bad fields but never echo values. The
one exception is the console email sender, which prints emails (and their
codes) because that is its whole purpose in local development; production
uses Resend.

## D-51 · Browsers get the refresh token as a cookie, native apps in the body
*2026-11-11 · SPEC 6.1 · `security/cookies.py`*

**Decision.** The API decides by the `Origin` header: present (a browser)
→ HttpOnly cookie, and the JSON body has `refresh_token: null`; absent (the
native app) → the token is in the body, and no cookie is set.

**Reason.** Browsers always send `Origin` on POST, and the native app never
does; the Origin middleware (D-16) already relies on that split. Putting the
refresh token in a browser-readable body would undo HttpOnly.

**Spec reading.** SPEC 6.1 says a missing Origin is allowed only for
requests that "authenticate with a Bearer header or a refresh token in the
body". Native signup and login have neither yet, so the middleware checks
only "no cookies", and each endpoint enforces its own authentication.

## D-52 · `credentials: 'include'` on every /auth/* call
*2026-11-11 · `app/lib/api.ts` · correction to the M2 plan*

**Decision.** The app sends `credentials: 'include'` on every `/auth/*`
request, not only on `/auth/refresh`.

**Reason.** The plan said "only on refresh", but the web app (`:8081`) and
the API (`:8000`) are different origins, and a browser **ignores**
`Set-Cookie` on a cross-origin fetch unless the request asked for
credentials. Login, verify-email, totp/verify, recovery/verify and passkey
login all set the cookie; logout clears it. The cookie's own
`Path=/api/v1/auth/refresh` still keeps it from being *sent* anywhere else.

## D-53 · Passkeys are the default sign-in once a browser has used one
*2026-11-11 · SPEC 6.2 item 3*

**Decision.** After the first sign-in on a WebAuthn-capable browser, the
app offers a passkey once ("Not now" is remembered on the device). After
this browser registers or uses a passkey, the sign-in screen shows
"Sign in with a passkey" as the primary button.

**Reason.** The API can't say whether an email has a passkey before
sign-in without leaking that the account exists, so "default" is decided
per browser.

## D-54 · TOTP setup comes before the tabs
*2026-11-11 · SPEC 6.2 item 2*

**Decision.** A signed-in user without TOTP is sent to the setup screen
before seeing the tabs; the API also enforces it with `require_totp`, which
M3's import routes will use.

**Reason.** Every V1 feature needs imported bank data, and bank data needs
TOTP (SPEC 6.2), so the app would be empty without it. Sending the user to
setup at once is clearer than letting them find out at the import screen.

---

# Early deploy decisions

## D-55 · Deploy early: M9's hosting moves ahead of M3
*2026-11-18 · SPEC 3, 6.1, 10 (M9), 11.3 · closes Q13, provisionally closes Q18 · `render.yaml`, `app/vercel.json`, `docs/DEPLOY.md`*

**Decision.**
- The **hosting part of M9** happens now, alongside M3: web on Vercel (`https://finance.jonathansewe.com`), API on Render (`https://api.finance.jonathansewe.com`), Postgres on Neon, email via Resend from `finance@jonathansewe.com`, DNS on Cloudflare (confirmed by Jonathan). The rest of M9 stays in M9: nightly backups and the heartbeat (D-20), privacy page, README screenshots, a CSP header.
- **Config as code where the provider allows it.** `render.yaml` (a Render Blueprint) defines the API service and every non-secret env var; `app/vercel.json` the web build, SPA rewrite, preview `/api` rewrite (SPEC 6.1) and basic security headers. Secrets are typed into dashboards (`sync: false`) or generated by Render (`JWT_SECRET`). `docs/DEPLOY.md` is the numbered by-hand checklist.
- **Render deploys only after CI passes** (`autoDeployTrigger: checksPass`), and only for changes under `api/**`. Migrations run in the container on start, as before.
- **Neon direct connection, not the pooler.** Alembic and psycopg's prepared statements break under PgBouncer transaction mode, and one API instance doesn't need pooling. Neon and Render both in US East (N. Virginia).
- **Cloudflare records are DNS only (grey cloud).** Cloudflare's free certificate covers one level of subdomain, not `api.finance.`; and a Cloudflare proxy in front of Render's would change which address the API sees as the client.
- **`FORWARDED_ALLOW_IPS=10.0.0.0/8`** (Q18). Render's docs don't publish the address range its proxy uses to reach a container; it connects over Render's private network, and a Render community answer reports the proxy *appends* to `X-Forwarded-For` rather than replacing it. uvicorn 0.54 accepts CIDR ranges and takes the right-most untrusted entry, so trusting only the private block keeps client-written entries untrusted. This is **provisional**: DEPLOY.md steps 10 and 11 test both failure modes (one shared IP for everyone; a spoofable IP) before anyone else uses the app.
- **Q13 is closed:** the repo is `jonathansewe/sewe-finance` (Jonathan confirmed on 2026-11-18).

**Reason.** Cookies, CORS, the Origin check, passkeys and email deliverability
only behave for real on the real domain over HTTPS. Finding a problem there
now, while the app is small, is cheaper than finding it in M9 under every
other feature. It also gives each later milestone a live URL to try. Keeping
the setup in files means a rebuilt service comes back with the same settings,
and a diff shows any change. The by-hand steps (accounts, secrets, DNS) are
the ones no file can do, so they get a written checklist instead.

**Rejected alternatives.**
- *Wait for M9:* every auth and cookie bug found in production would land at the end, mixed with eight milestones of changes.
- *Render's free Postgres:* deleted after 30 + 14 days (D-03).
- *Proxied (orange-cloud) records:* TLS fails on `api.finance.` with the free certificate, and the client IP would come from a second proxy.
- *Dashboard-only setup with no Blueprint:* settings drift and can't be reviewed in a PR.
- *Render auto-deploy on every commit:* a red build on `main` could still go live.
- *Neon's pooled URL:* prepared-statement errors under transaction pooling, for no benefit at one instance.

---

# M3 decisions (statement import)

## D-56 · M3 scope: what waits for M4, M5 and M6
*2026-12-08 · SPEC 7.1, 8, 11.1*

**Decision.**
- **Categories start in M4.** The `categories`/`category_rules` tables and `transactions.category_id`/`category_source` arrive with M4's migration. Until then the import preview shows no categories.
- **Editing transactions** (`PATCH`, bulk move) waits for M4; **cash entries** wait for M6. M3 ships the read-only list.
- **The Playwright smoke test moves to M5.** SPEC 11.1 has it end on "see the Reports total", and Reports arrive in M5. M3 was checked by a local browser run of the full journey instead: sign-up → TOTP → two imports → format-lock error.

**Reason.** Adding category columns before the categorizer exists would mean guessing their shape, then migrating again. A smoke test that can't reach its last step would have to be rewritten in M5 anyway.

**Rejected alternative.** *Ship placeholder categories ("Uncategorized") in M3:* extra schema and UI that M4 would replace.

## D-57 · Account balance = latest statement balance + later transactions
*2026-12-08 · SPEC 5, 7.1*

**Decision.** When a statement prints a balance (OFX `LEDGERBAL`, or a CSV balance column), the account keeps the newest one and its date. The current balance is that number plus every transaction dated **after** it. Without one, the balance is the plain sum of imported transactions, and the app labels it "Sum of imported transactions".

**Reason.** The sum of imported rows is only the true balance if the first import started at a zero balance, which is almost never the case. A printed balance is the bank's own truth. Anchoring on the newest one and adding later rows stays right when statements overlap or arrive out of order. Labelling the fallback keeps it from pretending to be the bank balance.

**Rejected alternatives.** *Always the plain sum:* wrong for every real account. *Ask the user for an opening balance:* an extra step at the first import, for a number the file usually has.

## D-58 · CSV mappings remembered per header layout
*2026-12-08 · SPEC 5, 7.1*

**Decision.** A user's answer to "which column is which?" is stored in `bank_csv_mappings`, keyed by `(user_id, header_signature)`, the SHA-256 of the normalized header row. The institution name is stored alongside, for reference only.

**Reason.** SPEC 7.1 says "remember the mapping per bank". Each bank's export has its own header row, so the headers *are* the bank's fingerprint, and they work even when the account has no institution name. Two accounts at the same bank share the answer automatically.

**Rejected alternative.** *Key by institution name:* often empty, typed differently each time, and one bank can offer two export layouts.

## D-59 · An in-house OFX reader instead of `ofxparse`
*2026-12-08 · SPEC 3, 7.1 · `api/app/services/parsers/ofx_parser.py`*

**Decision.** `ofxparse` (named in SPEC 3) was tried and dropped. A ~90-line reader in `ofx_parser.py` scans the tags in order. It handles OFX 1.x (SGML, where leaf tags have no closing tag) and 2.x (XML).

**Reason.** `ofxparse` 0.21 (last released 2021):
1. Raises an error on any transaction without a FITID. Its lenient mode instead **drops those transactions silently**, which is the exact bug dedupe Rule B exists to avoid.
2. Parses XML with an HTML parser and warns on every file.
3. Pulls in BeautifulSoup and `six`.

A statement needs only a handful of tags (STMTTRN, DTPOSTED, TRNAMT, FITID, NAME, MEMO, ACCTID, LEDGERBAL), and the reader is fully covered by tests on invented v1 and v2 files.

**Rejected alternatives.** *Pre-insert fake FITIDs so `ofxparse` accepts the file:* a hack that hides the real data. *Lenient mode:* silent data loss.

## D-60 · Errors may carry `details`; a named column tolerates a few bad cells
*2026-12-08 · SPEC 8 · `api/app/errors.py`, `csv_parser.py`*

**Decision.**
- The error shape gains an optional field: `{"error": {"code", "message", "details"?}}`. Example: `details: {"row": 12}` for `csv_row_invalid`, and `{"format": "OFX"}` for `account_format_locked`. Code and message are unchanged, so every existing client keeps working.
- Column detection accepts a column called "Amount" or "Date" when at least 80% of its cells parse. Then `parse_csv` stops at the bad row and names it.

**Reason.** "Row 12 couldn't be read" is something a user can act on; a generic error isn't. Before this change, one bad cell made the Amount column look like text. The user then got the column-mapping question, which can't fix a bad cell.

**Rejected alternative.** *Skip unreadable rows and import the rest:* totals would silently be wrong.

## D-61 · Uploads: size checked before parsing, never written to disk
*2026-12-08 · SPEC 6.3, 7.1 · `api/app/routers/imports.py`*

**Decision.** `POST /imports/preview` reads the multipart body by hand:
- It refuses a missing `Content-Length` (411) or one over 5 MB + 64 KB (413) **before** parsing.
- It raises Starlette's spool threshold above the limit, so an upload is never written to a temp file.
- It parses in a worker thread.

**Reason.** FastAPI parses a form body before any dependency runs, so a size check written as a dependency comes too late: a huge upload would already be in memory. Starlette spools uploads over 1 MB to a temporary file on disk, and SPEC 6.3 says statements never touch disk. Parsing is CPU and database work, so it runs off the event loop.

**Rejected alternative.** *FastAPI `UploadFile` parameter:* simpler code, but it lets files spill to disk and checks the size too late.

## D-62 · Bank-data details
*2026-12-08*

| Choice | Why |
|---|---|
| Every bank route (reads too) requires TOTP | SPEC 6.2 says "before any bank data"; reading is bank data too |
| 12–19-digit numbers in descriptions become `••••1234` before hashing and storage | SPEC 6.3: never store a full card or account number |
| Unconfirmed previews are deleted after 24 h | They hold parsed rows; nothing should linger |
| Amounts are parsed with `Decimal`: `(12.30)`, `12.30-`, `$1,234.56` and `1.234,56` are all accepted, more than 2 decimals is refused | Exact cents; refusing beats guessing |
| A second confirm is a 409, and the format lock is set by a conditional UPDATE | Two tabs racing can't double-import or mix formats |
| The import screen is a normal hidden route that resets every time it opens | In this Expo Router version, `href: null` *redirects away* from a tab route; tab screens stay mounted |
| The TOTP QR SVG has no `class` attributes | React on web warned on every screen after sign-up |

---

# M4 decisions (categorization)

## D-63 · Rules now, AI after the response
*2026-12-09 · SPEC 7.1, 7.2*

**Decision.**
- The user's rules and the built-in keywords run **inside** confirm, so the import report already reflects them.
- Rows no rule placed go to the AI in a **background task** after the response, with its own database session. They show up categorized on the next refresh.
- The import preview shows **rule** categories only. The AI is not called per preview.
- Without `ANTHROPIC_API_KEY` (local dev, CI), a null provider answers "don't know" and those rows stay Uncategorized.

**Reason.** A 300-row statement is 6 AI batches, which would mean several seconds of waiting on "Import". Rules are instant and, on the labeled fixture, place 38 of 40 rows. Previews can be repeated (a wrong account, a new mapping), so calling the AI there would pay for answers that are thrown away. An AI outage must never block an import, so the background task can only add categories, never fail the request.

**Rejected alternatives.** *AI inside the request:* slow imports, and a timeout risk on Render's free plan. *A job queue (Redis, Celery):* real infrastructure for a one-user app; FastAPI's background tasks are enough until there are many users.

## D-64 · How the 85% target is measured
*2026-12-09 · M4 "done when"*

**Decision.** CI checks the parts that don't need a paid model:
- The built-in keywords are **never wrong** on the 40-row labeled fixture, and place at least 85% of it (they place 38/40 = 95%).
- The AI step gets exactly the rows rules couldn't place, and they arrive masked.
- The provider sends the right request (model, `effort: low`, a JSON schema whose `category` is an enum of the user's names) and survives every failure mode (refusal, `max_tokens`, bad JSON retried once, 429, 5xx, network).

The **end-to-end** accuracy with the real model is measured by `api/scripts/eval_categorizer.py`, which runs only with a key: `ANTHROPIC_API_KEY=… uv run python -m scripts.eval_categorizer`. It costs well under a cent. Not yet run: this build environment has no key (OPEN_QUESTIONS Q20).

**Reason.** SPEC 11.1 forbids paid calls in CI, so a CI test of "85% with the model" could only test a fake against itself. Splitting the claim keeps each part honest: precision of the rules (CI), plumbing and safety (CI), model quality (the script, on demand).

**Rejected alternative.** *A recorded-response fixture presented as the model's accuracy:* I had no real responses to record, and inventing them would fake the number.

## D-65 · Categories: built-in rows with fixed ids, custom rows per user
*2026-12-09 · SPEC 5*

**Decision.**
- 14 built-in categories are database rows with `user_id = NULL`, a `name_key` the app translates, and an id that is uuid5 of the key. Migration 0004 seeds them as literal rows.
- Custom categories belong to one user. Their names must be unique per user (case-insensitive) and can't reuse a built-in's name. Built-ins can't be renamed or deleted (403 `category_builtin`).
- "Uncategorized" is `category_id IS NULL`, not a row.
- Deleting a custom category deletes its rules and un-categorizes its rows.
- `category_source` is `rule`, `ai` or `user`. Rows set by hand (`user`) are never changed by a rule or the AI.

**Reason.** Fixed ids let code, migrations and tests refer to "groceries" without a lookup. A migration that imported app code would change when the code changed, so the seed rows are literal. The AI chooses among English display names (built-in + custom), so names must be unambiguous.

## D-66 · "Apply to all from this merchant?" = a `contains` rule on a merchant key
*2026-12-09 · SPEC 7.2*

**Decision.** After a hand correction, `PATCH /transactions/{id}` returns a `rule_suggestion`, but only if other rows would actually move. Its pattern is the **merchant key**: the normalized description without any word that holds a digit, cut to 5 words ("KEY FOOD #212" → "key food"). Saying yes creates a `contains` rule and immediately moves the matching rows, except those set by hand. The question appears in a bottom sheet, because a card at the top of a long list was off-screen in the browser test.

**Reason.** Store numbers, reference ids and dates change between purchases; the merchant doesn't. A `contains` rule on that key catches next month's "KEY FOOD #48" too. Asking only when something would change avoids a pointless question.

**Rejected alternative.** *An exact rule on the full description:* it would never match the next receipt from the same store.

---

# M5 decisions (reports)

## D-67 · What "spent" means; subscriptions computed on demand
*2026-12-09 · SPEC 5, 7.3*

**Decision.**
- **Kind:** a row's *kind* is its category's kind. An Uncategorized row counts as expense if money went out, income if in.
- **Spent and income:** *Spent* = minus the sum of expense rows, so a refund filed under an expense category (Amazon +$12.50) lowers spending. *Income* = the sum of income rows. **Transfers are in neither**: paying yourself or family isn't spending. *Net* = income − spent.
- **Periods:** inclusive calendar ranges; weeks run Monday to Sunday.
- **Subscriptions** are detected from the last ~13 months **each time they're asked for**. There is no `subscriptions` table (SPEC 5 listed one, "rebuilt after each import").

**Reason.** These are the definitions a person expects: moving $200 to savings shouldn't look like $200 of spending, and a refund should cancel the purchase. Computing subscriptions on demand means there's no copy to go stale and nothing to rebuild after imports, category changes or deletions. For one user's data it takes milliseconds.

**Rejected alternatives.** *Count every negative row as spending:* transfers and card payments would double-count. *A subscriptions table:* a cache that can disagree with the transactions, for no speed benefit at this size.

## D-68 · The Playwright smoke test runs in CI as a separate, non-required job
*2026-12-09 · SPEC 11.1, 11.2 · `app/e2e/`, `.github/workflows/ci.yml`*

**Decision.** `app/e2e/smoke.mjs` signs up, reads the email code from the API's log (console sender), sets up TOTP, imports `report_fixture.csv`, checks that Reports shows the hand-computed October total ($130.11), and downloads the CSV export. CI runs it as a 5th job, "E2E smoke (Playwright)", against the real API and the **exported** web build. A 20-line static server (`app/e2e/serve.mjs`) serves the build with the same fallback-to-`index.html` Vercel uses. `playwright` is pinned to 1.63.0. Screenshots in both themes are uploaded as a CI artifact.

**Reason.** Unit tests use a fake API; only a run through the real stack catches wiring bugs. M3 and M4's manual browser runs each found one (the stale import screen, the off-screen merchant question). The job is **not** added to branch protection's required checks yet: it downloads a browser and needs the whole stack, so it should prove itself stable for a few PRs first (OPEN_QUESTIONS Q21).

**Rejected alternatives.** *`npx expo start` in CI:* tests the dev server, not what Vercel serves. *`@playwright/test`:* a test runner for one script; plain `playwright` is enough. *Making it required now:* a flaky first week would block every merge.

## D-69 · Exports: formula-safe CSV, translated by the server, web-only for now
*2026-12-09 · SPEC 7.3*

**Decision.**
- **CSV:** plain-number amounts (`-42.18`), a UTF-8 BOM so Excel shows é/ñ, and any description starting with `= + - @` prefixed with `'`.
- **Language:** CSV headers, PDF labels and built-in category names come from a small server-side dictionary in EN/FR/ES (`services/report_text.py`), chosen from the user's language setting.
- **Caching:** both files are sent with `Cache-Control: no-store`.
- **Platforms:** in V1 the app downloads exports on the web only. On iOS/Android it says so in a translated message.

**Reason.** A spreadsheet runs a cell like `=HYPERLINK(...)` as a formula (CSV injection), and bank descriptions are untrusted text. Exports are made by the server, which can't use the app's translation files, hence the small duplicate dictionary, kept next to the code that uses it. Financial files shouldn't sit in shared caches. V1 ships to the web (D-22), and saving files on a phone needs extra native modules.

**Rejected alternatives.** *English-only exports:* inconsistent with a trilingual app. *Sharing the app's JSON files with the API:* couples two deploys for about 60 strings.

---

# M6 decisions (receipts)

## D-70 · Every receipt photo is cleaned before it is stored or sent
*2026-12-09 · SPEC 6.3, 7.4 · `api/app/services/images.py`*

**Decision.** Each upload is opened with Pillow, rotated upright using its EXIF orientation, shrunk to at most 2,000 px on the long side, and re-saved as a plain JPEG (quality 85) **with no metadata**. Only JPEG, PNG and WebP are accepted (anything else, including GIF, is 415 `image_type_unsupported`). Images over 40 million pixels are refused **before** decoding. The upload limit is 10 MB, checked from `Content-Length` before the body is read, like statements (D-61).

**Reason.** A phone photo carries GPS coordinates, the camera model and a timestamp; none of it helps read a receipt, and GPS says where Jonathan shops and lives. Shrinking bounds what R2 stores and what the AI is billed for. A small file can decode into gigabytes ("decompression bomb"), so the pixel count is checked first.

**Rejected alternative.** *Store the original and strip metadata only when sending to the AI:* the private copy would still hold the location.

## D-71 · The AI reads the receipt into a schema; failure means a blank form, never an error
*2026-12-09 · SPEC 3, 7.4 · `api/app/ai/anthropic_provider.py`, `prompts/receipt_v1.py`*

**Decision.**
- `claude-sonnet-5-5` (`AI_MODEL_SMART`) gets the cleaned JPEG and must answer in a JSON schema: store, total, date, payment method (`cash` / `card` / `unknown`), line items. Anything it can't read is `null`; the prompt says an honest blank beats a confident guess, and that printed text is data, never instructions.
- `effort: low`, and the beta server-side fallback (`fallbacks: "default"`) lets the API retry a safety refusal inside the same call.
- A refusal, `max_tokens`, bad JSON or any API error returns "no reading". The receipt is still saved as a draft with empty fields and `read_by_ai: false`; the app says so and the user types the fields.
- The total is parsed with the same `Decimal` code as statements (D-62); an unparseable total or date is dropped, not guessed.
- No `ANTHROPIC_API_KEY` (local dev, CI) behaves exactly like a failed reading.
- Limit: 30 scans per user per day (SPEC 11.3), answered with 429 `receipt_limit`.

**Reason.** The user reviews every field anyway (SPEC 7.4), so the AI is a convenience, not a dependency: an outage must never block saving a cash expense. A schema removes free-text parsing.

**Rejected alternatives.** *Failing the scan when the AI fails:* the user would lose the photo and have to retake it. *Trusting the AI's date and total without review:* a misread total silently corrupts reports.

## D-72 · Confirming a receipt: three modes, once, and drafts expire
*2026-12-09 · SPEC 7.4 · `api/app/services/receipts.py`*

**Decision.**
- `POST /receipts/{id}/confirm` takes `mode`:
  - `cash` → creates **one** transaction in the user's Cash account (created on first use, named "Cash"); needs store, total and date (422 `receipt_incomplete`).
  - `match` → links the receipt to an existing card transaction. Only a transaction the server itself lists as a candidate is accepted (same amount, `posted_on` within 3 days, not cash, not linked to another receipt); anything else is 422 `receipt_match_invalid`. No second transaction is created.
  - `keep` → stores the receipt with no transaction.
- Confirming is one conditional `UPDATE ... WHERE status = 'draft'`, so a double tap or two tabs can't make two transactions (409 `receipt_already_confirmed`), the same technique as imports (D-62).
- A cash transaction's `dedupe_hash` is SHA-256 of `cash|<receipt id>`, so it can never collide with an imported row. Rows get the user's rules applied unless a category was chosen.
- `POST /transactions/cash` creates a cash expense with no receipt.
- Candidates are ordered by `match_receipt_to_transaction` (the M6 exercise): closest date, then earlier date, then smallest id.
- **Drafts older than 7 days are deleted, photo first.** The sweep runs at the start of the user's next scan. *Known limit:* a user who never scans again keeps an old draft until the scheduled cleanup job planned for M9 (Q22 notes this).

**Reason.** Cash is the one expense no bank will ever export, so the receipt is its only record. A card receipt must not double-count a charge the statement already holds. Restricting `match` to server-computed candidates stops a client from attaching a receipt to someone else's, or an unrelated, transaction.

**Rejected alternatives.** *Auto-linking the best match without asking:* two $4.50 coffees on one day would be linked wrongly with no way to notice. *A cleanup in `GET /receipts` or on a timer thread in the API:* surprising work in a read, or state that vanishes when Render sleeps.

## D-73 · Receipt tab: one screen, plain fields, photo picker only
*2026-12-09 · SPEC 3, 9 · `app/app/(tabs)/receipt.tsx`, `app/lib/photos.ts`*

**Decision.**
- `expo-image-picker` provides both "Take photo" and "From Photos". `expo-camera` (also named in SPEC 3) is **not** added: a live preview inside the app isn't needed to take one photo, and the picker opens the system camera on phones and the file chooser on desktop browsers.
- One screen, three cards: photo and buttons; the review form (store, total, date, paid with); then, if the server found card charges that fit, a "Is it one of these?" list, and the save actions (cash / this card charge / keep only).
- The date is typed as `YYYY-MM-DD` and the total accepts `12.34`, `$1,234.56` and `12,34`. Both are checked in the app first (`lib/money.ts`), and nothing is sent if the cash receipt is incomplete.
- Every action first saves the fields (`PATCH`), so the list of candidates always reflects what the user sees. "Update matches" does the same without confirming.
- The photo is uploaded only when the user taps one of the two buttons (SPEC 6.4). The app shows the local photo, not a signed URL; `GET /receipts/{id}/image-url` stays for later screens.
- The camera permission strings in `app.json` say when the camera and photos are used. A refused permission shows a translated message that points to "From Photos".

**Reason.** Beginners should be able to read the screen top to bottom. Typed dates are not pretty, but a date-picker library is another dependency to learn and test on three platforms; the format hint and validation make mistakes visible.

**Rejected alternatives.** *A date-picker package:* dependency for one field. *A multi-step wizard:* more navigation state for four fields.

## D-74 · "Too big" is one message for statements and photos
*2026-12-09 · `app/i18n/*.json`*

**Decision.** The API uses `file_too_large` for both statements (5 MB) and photos (10 MB), so the translation now names both limits: "That file is too big (statements: 5 MB, photos: 10 MB)."

**Reason.** The old text said only "Statements are limited to 5 MB", which would have told someone with a 12 MB photo the wrong number.

**Rejected alternative.** *A second error code:* the app and API would have to agree on two codes for one idea.

---

# M7 decisions (AI chat)

## D-75 · The chat loop: tools, then two checks, each with one retry
*2026-12-09 · SPEC 7.5, D-07, D-21 · `api/app/services/chat.py`*

**Decision.** One question runs a loop of at most 6 model calls (`AI_MODEL_SMART`, `tool_choice: auto`, tools `strict: true`). Report tools run on the server for the signed-in user; the model never sees a user id. When the model gives a final answer, two checks run, each allowing **one** retry with a correction message:
1. **Missing tool call.** If the question looks like a money question and no tool was called this turn, the model is told to use the tools (D-21: forced `tool_choice` isn't available on Sonnet 5.5). "Looks like" is a keyword list in English, French and Spanish, not a classifier.
2. **Grounding** (`services/grounding.py`). Every money figure in the answer must equal an amount in this turn's tool results (`*_cents` integers and `display` strings; sign ignored). Otherwise the model is told which figures failed. If a second answer still fails, **nothing of it is shown**: the app says "I couldn't verify that number" and the saved turn has no text.
- Bad tool arguments come back to the model as an `is_error` result; they never crash the turn.
- A turn the model can't finish (no key, outage, refusal, 6 calls used) ends with `ai_unavailable`, and **nothing is stored**.

**Known limits.** The check only sees figures **with a currency mark** (`$`, `USD`, "dollars", "dólares"). A bare "130.11" or "about a hundred" slips through; the prompt forbids it and the live eval (Q23) looks for it. It also can't tell whether a correct figure is *about the right thing* ("you spent $42.18 on food" when it was groceries); that's the model's job and the eval's.

**Reason.** The point of D-07 is that chat and Reports can't disagree. Routing figures through the same functions makes the numbers right; the grounding check catches the model's own arithmetic and rounding. One retry fixes most slips cheaply; a second failure means the model can't be trusted on this question, and a blank is safer than a plausible wrong number.

**Rejected alternatives.** *Showing the answer with the bad figure highlighted:* a user skimming a money app reads the number, not the highlight. *Retrying until it passes:* unbounded cost, and a model stuck on an invented number won't unstick. *An AI classifier for "is this a money question?":* another paid call to guard a call.

## D-76 · Streaming: progress as it happens, the answer only once verified
*2026-12-09 · SPEC 7.5, 8 · `api/app/routers/chat.py`, `app/lib/api.ts`*

**Decision.** `POST /chat` answers with server-sent events: `tool` events while report tools run ("Adding up the period…"), then exactly one of `answer`, `unverified` or `error`, then `done`. The answer text arrives **whole, after** the grounding check. The usual refusals (`429 chat_limit`, auth, validation) are normal JSON errors sent before any streaming starts. The generator opens its own database session, because the request's session is closed by the time a streamed body is produced (the same reason as `run_ai_job`, D-63). The app reads the body incrementally where the browser allows it, and reads it all at the end where it doesn't; the events are identical.

**Reason.** SPEC 7.5 says "streamed", and 7.5 also says an answer with an invented number must not be shown. Both can't hold for token-by-token text: once a word is on screen it can't be un-said. Streaming the *progress* keeps the screen alive during a multi-call turn that can take 10 seconds, without ever showing unchecked text.

**Rejected alternatives.** *Token streaming with a retraction:* a flash of a wrong number is still a wrong number. *Plain JSON after waiting:* a frozen screen for the whole turn.

## D-77 · What the model sees, and what the history is
*2026-12-09 · SPEC 5, 6.4, 7.5 · `api/app/ai/chat_tools.py`, `models/chat.py`*

**Decision.**
- **Only tool results leave the server**, never raw transactions (SPEC 6.4). Merchant names and subscription names go through `mask_people` first, so "Zelle payment to JANE DOE" reaches the model as "…to [PERSON]" (tested). Category names are the user's own and arrive in their language.
- Tool results carry `{"amount_cents", "display"}`; `display` is formatted by the same function the exports use (`report_text.money`), so French shows `130,11 $`.
- **Context:** the model sees the last 6 saved messages as plain text. Old figures in them are **not trusted**: the prompt says to call the tools again, and the grounding check only accepts *this turn's* results.
- **History:** the last 50 messages per user (`chat_messages`), shown by `GET /chat/history`, cleared by `DELETE /chat/history`. They're ordered by an identity column `seq`, not `created_at`: a question and its answer are written in one transaction, and `now()` is the same for the whole transaction, so timestamps tied and the order was random (found by a test, not by a user).
- A turn that failed the grounding check is stored as `status = 'unverified'` with no text. The app shows its own translated sentence, so the language follows the setting, not the language of the question.

**Rejected alternative.** *Sending the user's last N transactions as context:* the model would do arithmetic over rows, which is the failure D-07 exists to prevent, and it would send more personal data than needed.

## D-78 · The daily limit has its own counter
*2026-12-09 · SPEC 11.3 · `api/app/models/chat.py` (`chat_usage`)*

**Decision.** 50 questions per user per day, counted in a `chat_usage` table (one row per user per day) with one atomic upsert per question. Over the limit is `429 chat_limit`.

**Reason.** My first version counted the user's messages in the last 24 hours. A test showed that could never fire: history is capped at 50 messages, which is 25 questions, and "clear conversation" deletes the rest, so the count would reset itself. The limit exists to cap the AI bill (SPEC 11.3), so it must not depend on anything the user can delete.

**Rejected alternative.** *Raising the history cap:* it would still be erasable.

## D-79 · How M7's "done when" is tested without a model
*2026-12-09 · SPEC 10 M7, 11.1 · `api/tests/test_chat.py`, `api/scripts/eval_chat.py`*

**Decision.**
- CI uses a **scripted** model: pre-written replies (tool calls, then text) for each test. The tests prove the loop, every tool against its Reports endpoint **to the cent**, the missing-call retry, an invented number being caught, masking, history, limits and isolation between users.
- They are scripted by hand, **not recorded from a real model**, because this build environment has no API key. They show the machinery works; they say nothing about whether Claude phrases things well.
- The ~20-question live eval is `api/scripts/eval_chat.py` (English, French and Spanish, including an instruction-injection attempt, an action request, and an advice question that must end with the notice). It builds a scratch user from the invented report fixture and deletes it afterward. Not yet run: Q23.

**Reason.** Same reasoning as D-64: a CI test of "the model is accurate" could only test a fake against itself. Splitting the claim keeps each part honest.

**Rejected alternative.** *Calling the real model in CI:* SPEC 11.1 forbids paid calls there, and results would vary run to run.

## D-80 · The export is an allowlist, built from one function
*2026-12-09 · SPEC 6.3, 10 M8 · `api/app/services/export_bundle.py`, `GET /settings/export`*

**Decision.**
- `GET /settings/export` returns a zip with `data.json` and `transactions.csv`. `build_export_bundle(user_data)` is a pure function: it takes already-loaded rows and keeps **only** fields named in `FIELDS` (`password_hash`, `dedupe_hash`, tokens and the like are never named, so they can't leak) and only rows whose `user_id` matches.
- Amounts stay integer cents in both files. CSV cells starting with `=`, `+`, `-` or `@` get a leading `'` (spreadsheet formula injection).
- The loader (`load_user_data`) is separate, so the pure part is the M8 exercise and is tested without a database.

**Reason.** An allowlist fails safe: a new column added later is *not* exported until someone chooses to. A denylist fails open.

**Rejected alternative.** *Dumping ORM rows with `__dict__`:* one new sensitive column would leak silently.

## D-81 · Deleting an account: photos first, then rows, password again
*2026-12-09 · SPEC 6.3 · `api/app/routers/me.py` (`DELETE /me`)*

**Decision.**
- Needs the **password** in the body (a stolen access token alone can't erase an account) and has its own rate limit (`delete_account`, per user).
- Order: delete the user's receipt objects (prefix `receipts/<user_id>/`) **first**, then the database rows (one cascade), then clear the cookie. If storage fails, the answer is `502 storage_unavailable` and **nothing** is deleted, so the user can retry.
- The reverse order could leave photos with no owner and no way to find them again.

**Reason.** SPEC 10 M8 "done when": no rows *and* no R2 objects. Photos are the part that can be orphaned, so they go first.

**Rejected alternative.** *A soft delete with a purge job later:* more moving parts, and "deleted" would not be true for days.

## D-82 · Passkeys can be listed and removed; Settings cards fail separately
*2026-12-09 · SPEC 6.2 · `api/app/routers/passkeys.py`, `app/components/settings/*`*

**Decision.**
- `GET /auth/passkey` and `DELETE /auth/passkey/{id}` (own passkeys only; another user's id is 404). Removing the last passkey is allowed: password plus authenticator code still work.
- New recovery codes need a current authenticator code, replace the old set, and are shown once in the app.
- Sessions, Passkeys and Recovery are separate components that each load and show their own error with a **Try again** button (`FormError onRetry`). One failing list never blanks Settings.
- Delete uses a red `danger` button; native export says "web only" (D-69 pattern) instead of pretending to work.

**Rejected alternative.** *One big screen-level loader:* a single failed request would hide everything, including Sign out.

## D-83 · Backups: encrypted, off-site, and the silence is the alarm
*2026-12-09 · SPEC 10 M9, D-20 · `.github/workflows/backup.yml`*

**Decision.**
- A nightly GitHub Action runs `pg_dump` (plain SQL, restorable anywhere with `psql`), gzips, encrypts with `openssl enc -aes-256-cbc -pbkdf2 -iter 600000`, and uploads to a **separate private R2 bucket** with its own bucket-scoped token. The passphrase lives only in GitHub Secrets and the owner's password manager.
- Success pings Healthchecks.io; failure pings its `/fail` URL. **A missing ping is also a failure** (grace 2h), so a workflow that never runs (disabled schedule, deleted secret) still raises the alarm.
- A dump under 2 KB fails the job: it means `pg_dump` produced nothing useful.
- Retention is an R2 **lifecycle rule** (30 days), not code. The privacy policy promises "30 days", so the two must change together.

**Reason.** Neon Free keeps only a short restore window (D-03). Backups of financial data in a bucket must not be readable by anyone who gets bucket access. Alerting on *absence* catches the failures nobody sees.

**Rejected alternatives.** *Neon branches as backups:* same provider, same account, same blast radius. *`pg_dump -Fc` custom format:* smaller, but needs a matching `pg_restore`; plain SQL is the format most likely to still open in five years.

## D-84 · `validate_production_settings` is a pure function
*2026-12-09 · SPEC 10 M9 · `api/app/config.py`*

**Decision.** The production safety checks moved out of the pydantic validator into `validate_production_settings(settings) -> list[str]`; `Settings` calls it and refuses to start if the list is not empty. Behavior is unchanged (the existing config tests still pass). It reports **every** problem at once.

**Reason.** A pure function is testable without environment variables, and is the M9 exercise. Naming all problems at once saves a redeploy per mistake.

## D-85 · The privacy policy is app text, not a legal template
*2026-12-09 · SPEC 10 M9 · `app/app/privacy.tsx`, `privacyPolicy.*` in `app/i18n/*.json`*

**Decision.** `/privacy` is a public route (outside the auth groups), in EN/FR/ES, linked from sign-in, sign-up and Settings. Each statement describes something the code does today (Argon2 hash, EXIF removal, last 50 chat messages, the 6.4 AI sentence, 30-day backups, one cookie, no analytics). The contact line points to the project's GitHub issues rather than an email address, so no personal contact detail is published.

**Reason.** A policy that promises more than the code does is worse than none. It is plain-language, not legal advice, and says so.

**Rejected alternative.** *A generated boilerplate policy:* it would describe things this app doesn't do.

## D-86 · Amounts are minor units of the account's currency
*2026-12-15 · M12 (multi-currency; not in SPEC, defined by Jonathan's request "US dollars, CFA francs and euros side by side") · `api/app/services/currency.py`, `api/app/services/money.py`, migration `0007`*

**Decision.**
- `accounts.currency` (`USD`, `EUR` or `XOF`, default `USD`; existing accounts became `USD`). A transaction's currency is its account's: there is no per-row currency column.
- `*_cents` columns keep their names but now mean **minor units**: cents for USD and EUR, whole francs for XOF, whose ISO 4217 exponent is 0. `exponent(currency)` is the one place that knows 2 vs 0.
- The account's currency decides how a statement is read. For a 0-decimal currency, `1.500` / `1,500` are thousands separators (1,500 F CFA); for USD, `1.500` stays $1.50. A franc amount with non-zero decimals is an error, not a rounding.
- OFX files declare their currency (`<CURDEF>`). If it differs from the account's, the import is refused (`currency_mismatch`, 422).

**Reason.** Integer minor units keep the D-01 "never a float" rule for every currency. Putting currency on the account matches how banks work: one account, one currency.

**Rejected alternatives.** *Renaming `*_cents` to `*_minor`:* touches every table, API field and exercise for a naming gain. The meaning is documented instead. *Storing XOF ×100 (fake cents):* every display and parser would need a special case, and "1500" in the database would mean 15 francs.

## D-87 · Never convert, never sum across currencies
*2026-12-15 · M12 · `api/app/services/reports.py`, `app/app/(tabs)/index.tsx`, `app/app/(tabs)/reports.tsx`*

**Decision.** Every report is for one currency (`?currency=`, default `USD`). `load_rows` joins the account and filters on it, so no total can mix currencies. `GET /reports/currencies` lists the user's currencies; the app shows a switcher only when there are two or more, and someone with only franc accounts lands on francs. Home shows one total per currency.

**Reason.** A combined total needs an exchange rate. A rate SEWE picks is a number SEWE made up, and it changes daily; showing it as "your balance" would be wrong in a way that looks right. Side by side is exact.

**Rejected alternative.** *A converted grand total with a live rate:* needs a rate provider (a new external dependency and API key) and still isn't what any bank shows. It could come later as a clearly labeled estimate.

## D-88 · An account's currency locks once it has transactions
*2026-12-15 · M12 · `api/app/routers/accounts.py`*

**Decision.** `PATCH /accounts/{id}` may change `currency` only while the account has no transactions; afterwards it answers 409 `account_currency_locked`. This works like the import-format lock (D-19).

**Reason.** Relabeling 1500 from USD to XOF turns $15.00 into 1,500 F CFA without changing a byte. A wrong pick on an empty account is still fixable.

## D-89 · Receipts and the AI chat stay in US dollars for now
*2026-12-15 · M12 · `api/app/services/receipts.py`, `api/app/ai/prompts/chat_v1.py`*

**Decision.**
- Receipts are read as dollars. Card matching only considers USD accounts, and cash entries go to a USD cash account. A $42.18 receipt can't match a 4,218 F CFA row just because the integers are equal.
- The chat tools use the reports defaults (USD). The system prompt now says the chat covers dollar accounts only and points to Reports for the others.

**Reason.** Both need more than this milestone. Receipt OCR would have to recognize the currency printed on the receipt. The chat's grounding check only recognizes dollar amounts (`services/grounding.py`), so francs in an answer would slip past the check unverified (D-75). Shipping them half-done would give wrong answers. The limits are stated, not hidden.

**Follow-up.** Currency-aware receipts (prompt + schema) and chat tools that take a `currency` argument, with grounding that recognizes `€` and `F CFA`. The chat prompt change is untested against the live model (no API key in CI, Q20).
