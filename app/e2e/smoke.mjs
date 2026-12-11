// Smoke test (SPEC 11.1): sign up → verify email → TOTP → import a fixture
// CSV → Reports shows the hand-computed total → CSV export downloads.
// Runs against a real API and the web build. Needs:
//   APP_URL (default http://localhost:8081)
//   API_LOG  the API's log file, where the console email sender prints codes
//   FIXTURE  a statement CSV;  EXPECT_SPENT  the total to find, e.g. "$130.11"
//   REPORT_MONTH  e.g. "October 2026": the Reports month to step back to
//   RECEIPT_PHOTO  a receipt image: the Receipt tab step reads and saves it
//   OUT  folder for screenshots (both themes)
import { chromium } from 'playwright';
import { Buffer } from 'node:buffer';
import { createHmac } from 'node:crypto';
import { mkdirSync, readFileSync } from 'node:fs';

const APP = process.env.APP_URL ?? 'http://localhost:8081';
const API_LOG = process.env.API_LOG;
const FIXTURE = process.env.FIXTURE;
const EXPECT_SPENT = process.env.EXPECT_SPENT;
const REPORT_MONTH = process.env.REPORT_MONTH;
const RECEIPT_PHOTO = process.env.RECEIPT_PHOTO;
const OUT = process.env.OUT ?? 'e2e-output';
mkdirSync(OUT, { recursive: true });

const B32 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
function totp(secret) {
  let bits = '';
  for (const c of secret.replace(/=+$/, '').toUpperCase()) bits += B32.indexOf(c).toString(2).padStart(5, '0');
  const key = Buffer.from(bits.match(/.{8}/g).map((b) => parseInt(b, 2)));
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30000)));
  const h = createHmac('sha1', key).update(counter).digest();
  const o = h[19] & 15;
  return String((h.readUInt32BE(o) & 0x7fffffff) % 1e6).padStart(6, '0');
}

function fail(message) {
  console.error(`SMOKE FAILED: ${message}`);
  process.exit(1);
}

const browser = await chromium.launch();
const page = await (await browser.newContext({ viewport: { width: 390, height: 844 }, colorScheme: 'light', acceptDownloads: true })).newPage();
const errors = [];
page.on('pageerror', (e) => errors.push(e.message));
// A blocked script, style, font, image or request shows up as a console error.
page.on('console', (m) => {
  if (m.type() === 'error' && /Content Security Policy|Refused to/i.test(m.text())) errors.push(`CSP: ${m.text()}`);
});
const tid = (id) => page.locator(`[data-testid="${id}"]`);
const email = `smoke+${Date.now()}@example.com`;
try {
  await page.goto(`${APP}/sign-up`, { waitUntil: 'networkidle' });
  await tid('email').fill(email);
  await tid('password').fill('correct horse battery staple');
  await tid('sign-up').click();
  await tid('code').waitFor();
  let code = null;
  for (let i = 0; i < 40 && !code; i++) {
    const log = readFileSync(API_LOG, 'utf8');
    const at = log.lastIndexOf(email);
    const match = at >= 0 && log.slice(at).match(/\b(\d{6})\b/);
    if (match) code = match[1];
    else await page.waitForTimeout(250);
  }
  if (!code) fail('no verification code in the API log');
  await tid('code').fill(code);
  await tid('verify').click();
  await tid('totp-secret').waitFor({ timeout: 20000 });
  const totpSecret = (await tid('totp-secret').innerText()).replace(/\s/g, '');
  const setupCode = totp(totpSecret);
  await tid('code').fill(setupCode);
  await tid('totp-confirm').click();
  await tid('recovery-saved').click();
  await tid('not-now').click();

  await tid('import-start').click();
  await tid('account-name').fill('Checking');
  const [chooser] = await Promise.all([page.waitForEvent('filechooser'), tid('choose-file').click()]);
  await chooser.setFiles(FIXTURE);
  await tid('preview').click();
  await tid('confirm').click({ timeout: 20000 });
  await tid('import-report').waitFor();

  await page.goto(`${APP}/reports`, { waitUntil: 'networkidle' });
  await tid('spent-total').waitFor({ timeout: 20000 });
  for (let i = 0; i < 120 && (await tid('period-label').innerText()) !== REPORT_MONTH; i++) {
    await tid('previous').click();
    await page.waitForTimeout(300);
  }
  await page.waitForFunction(
    ([sel, want]) => document.querySelector(sel)?.textContent === want,
    ['[data-testid="spent-total"]', EXPECT_SPENT],
    { timeout: 10000 },
  ).catch(async () => fail(`Reports total was ${await tid('spent-total').innerText()}, expected ${EXPECT_SPENT}`));
  await page.screenshot({ path: `${OUT}/reports-light.png`, fullPage: true });
  await tid('theme-toggle').click();
  await page.waitForTimeout(300);
  await page.screenshot({ path: `${OUT}/reports-dark.png`, fullPage: true });

  const [download] = await Promise.all([page.waitForEvent('download'), tid('export-csv').click()]);
  const csv = readFileSync(await download.path(), 'utf8').replace(/^﻿/, '');
  if (!csv.startsWith('Date,Description,Amount,Category,Account')) fail('CSV export has the wrong header');
  // Receipt: photo → review → cash expense. With no AI key the fields come
  // back empty, which is exactly the "fill it in yourself" path.
  await page.goto(`${APP}/receipt`, { waitUntil: 'networkidle' });
  const [photoChooser] = await Promise.all([page.waitForEvent('filechooser'), tid('from-photos').click()]);
  await photoChooser.setFiles(RECEIPT_PHOTO);
  await tid('receipt-merchant').waitFor({ timeout: 20000 });
  await tid('receipt-merchant').fill('Corner Deli');
  await tid('receipt-total').fill('10.25');
  await tid('receipt-date').fill('2026-09-15');
  await page.screenshot({ path: `${OUT}/receipt-review.png`, fullPage: true });
  await tid('add-cash').click();
  const saved = await tid('receipt-report').innerText({ timeout: 20000 });
  if (!saved.includes('Corner Deli') || !saved.includes('$10.25')) fail(`receipt report was: ${saved}`);
  // Chat: with no AI key the API answers through the stream with
  // "ai_unavailable"; seeing the translated message proves the browser sent
  // the question, read the event stream and mapped the error code.
  await page.goto(`${APP}/chat`, { waitUntil: 'networkidle' });
  await tid('chat-input').fill('How much did I spend this month?');
  await tid('chat-send').click();
  await tid('form-error').waitFor({ timeout: 20000 });
  const chatError = await tid('form-error').innerText();
  if (!chatError.includes("AI isn't available")) fail(`chat error was: ${chatError}`);
  await page.screenshot({ path: `${OUT}/chat-light.png`, fullPage: true });
  // Settings (M8): sessions, export, privacy page, new recovery codes, then
  // delete the account and prove the credentials no longer work.
  await page.goto(`${APP}/settings`, { waitUntil: 'networkidle' });
  await page.getByText(/this device/).first().waitFor({ timeout: 20000 });
  await page.screenshot({ path: `${OUT}/settings-light.png`, fullPage: true });
  const [bundle] = await Promise.all([page.waitForEvent('download'), tid('export-all').click()]);
  const zip = readFileSync(await bundle.path());
  if (zip.subarray(0, 2).toString() !== 'PK') fail('export is not a zip file');
  if (!zip.includes('data.json') || !zip.includes('transactions.csv')) fail('export zip is missing a file');
  await tid('privacy-link').click();
  await page.getByText('What this app is').waitFor({ timeout: 20000 });
  await page.screenshot({ path: `${OUT}/privacy-light.png`, fullPage: true });
  await page.goto(`${APP}/settings`, { waitUntil: 'networkidle' });
  // A code can be used once; wait for the next 30-second window.
  while (totp(totpSecret) === setupCode) await page.waitForTimeout(1000);
  await tid('recovery-start').click();
  await tid('recovery-totp').fill(totp(totpSecret));
  await tid('recovery-make').click();
  await tid('new-recovery-codes').waitFor({ timeout: 20000 });
  await tid('recovery-done').click();
  await tid('delete-start').click();
  await tid('delete-password').fill('correct horse battery staple');
  await tid('delete-confirm').click();
  await tid('email').waitFor({ timeout: 20000 }); // back at sign-in
  await tid('email').fill(email);
  await tid('password').fill('correct horse battery staple');
  await tid('sign-in').click();
  await tid('form-error').waitFor({ timeout: 20000 });
  if (errors.length) fail(`page errors: ${errors.join(' | ')}`);
  console.log(`SMOKE OK: ${REPORT_MONTH} spent ${EXPECT_SPENT}; cash receipt saved; chat stream read; settings export, privacy page, recovery codes, account deleted; CSV has ${csv.trim().split('\n').length - 1} rows`);
} finally {
  await browser.close();
}
