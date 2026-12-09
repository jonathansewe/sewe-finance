/** Period stepping and labels never drift across months or time zones. */

import { periodLabel, shift } from '@/lib/dates';

it('steps periods', () => {
  expect(shift('2026-01-31', 'month', 1)).toBe('2026-02-01'); // not March 3
  expect(shift('2026-03-15', 'month', -1)).toBe('2026-02-01');
  expect(shift('2026-10-14', 'week', -1)).toBe('2026-10-07');
  expect(shift('2026-01-01', 'day', -1)).toBe('2025-12-31');
  expect(shift('2026-06-30', 'year', 1)).toBe('2027-06-30');
});

it('labels periods per language', () => {
  expect(periodLabel('month', '2026-10-01', '2026-10-31', 'en')).toBe('October 2026');
  expect(periodLabel('month', '2026-10-01', '2026-10-31', 'fr')).toBe('octobre 2026');
  expect(periodLabel('week', '2026-10-12', '2026-10-18', 'en')).toBe('Oct 12 – Oct 18');
  expect(periodLabel('year', '2026-01-01', '2026-12-31', 'es')).toBe('2026');
});
