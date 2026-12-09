/**
 * Show cents and dates the way each language writes them (SPEC 9).
 *
 * The API only ever sends integer cents and ISO dates; this is the single
 * place they become text. "-1234.5" dollars is written "-$1,234.50" in
 * English and "-1 234,50 $US" in French.
 */

import { INTL_LOCALE, isLanguage, type Language } from '@/i18n';

function locale(language: string): string {
  return INTL_LOCALE[isLanguage(language) ? language : 'en'];
}

export function formatCents(cents: number, language: Language | string): string {
  return new Intl.NumberFormat(locale(language), {
    style: 'currency',
    currency: 'USD',
    currencyDisplay: 'narrowSymbol',
  }).format(cents / 100);
}

/** "2026-10-03" → "Oct 3" / "3 oct." — read as a calendar date, no time zone. */
export function formatDay(iso: string, language: Language | string, withYear = false): string {
  const [y, m, d] = iso.split('-').map(Number);
  return new Intl.DateTimeFormat(locale(language), {
    month: 'short',
    day: 'numeric',
    ...(withYear ? { year: 'numeric' } : {}),
  }).format(new Date(y, m - 1, d));
}

/**
 * What a person typed in a money field → integer cents, or null.
 *
 * Accepts "12", "12.5", "$1,234.56" and the French/Spanish "12,34". More
 * than 2 decimals, zero, negatives and words are refused: a wrong total
 * must be fixed by the user, not guessed.
 */
export function parseDollars(text: string): number | null {
  const cleaned = text.replace(/[$\s]/g, '');
  // A comma followed by 1-2 digits at the end is a decimal comma ("12,34").
  const normal = /,\d{1,2}$/.test(cleaned) ? cleaned.replace(/\./g, '').replace(',', '.') : cleaned.replace(/,/g, '');
  if (!/^\d+(\.\d{1,2})?$/.test(normal)) return null;
  const [whole, frac = ''] = normal.split('.');
  const cents = Number(whole) * 100 + Number(frac.padEnd(2, '0'));
  return cents > 0 && cents < 100_000_000 ? cents : null;
}

/** "2026-10-03" if it is a real calendar date, else null. */
export function parseIsoDate(text: string): string | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(text.trim());
  if (!m) return null;
  const [y, mo, d] = [Number(m[1]), Number(m[2]), Number(m[3])];
  const date = new Date(Date.UTC(y, mo - 1, d));
  const real = date.getUTCFullYear() === y && date.getUTCMonth() === mo - 1 && date.getUTCDate() === d;
  return real ? text.trim() : null;
}
