/**
 * Calendar helpers for Reports: today's ISO date, moving a period back or
 * forward, and a readable label ("October 2026", "Oct 12 – 18").
 *
 * Dates are built from year/month/day numbers (never `new Date('2026-10-01')`,
 * which is UTC midnight and shows as Sept 30 in New York).
 */

import { INTL_LOCALE, isLanguage } from '@/i18n';

import type { ReportPeriod } from './api';

const pad = (n: number) => String(n).padStart(2, '0');

export function toIso(d: Date): string {
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

export function fromIso(iso: string): Date {
  const [y, m, d] = iso.split('-').map(Number);
  return new Date(y, m - 1, d);
}

export function todayIso(): string {
  return toIso(new Date());
}

/** The same day one period earlier (step = -1) or later (+1). */
export function shift(iso: string, period: ReportPeriod, step: number): string {
  const d = fromIso(iso);
  if (period === 'day') d.setDate(d.getDate() + step);
  if (period === 'week') d.setDate(d.getDate() + 7 * step);
  if (period === 'month') {
    d.setDate(1); // avoid Jan 31 + 1 month = March 3
    d.setMonth(d.getMonth() + step);
  }
  if (period === 'year') d.setFullYear(d.getFullYear() + step);
  return toIso(d);
}

export function periodLabel(period: ReportPeriod, start: string, end: string, language: string) {
  const locale = INTL_LOCALE[isLanguage(language) ? language : 'en'];
  const s = fromIso(start);
  if (period === 'day') {
    return new Intl.DateTimeFormat(locale, { weekday: 'short', month: 'short', day: 'numeric' }).format(s);
  }
  if (period === 'month') {
    return new Intl.DateTimeFormat(locale, { month: 'long', year: 'numeric' }).format(s);
  }
  if (period === 'year') return String(s.getFullYear());
  const short = new Intl.DateTimeFormat(locale, { month: 'short', day: 'numeric' });
  return `${short.format(s)} – ${short.format(fromIso(end))}`;
}
