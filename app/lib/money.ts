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
