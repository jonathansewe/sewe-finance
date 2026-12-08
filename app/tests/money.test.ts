/** Cents and dates are formatted per language, with no time-zone shift. */

import { formatCents, formatDay } from '@/lib/money';

it('formats cents in each language', () => {
  expect(formatCents(-123456, 'en')).toBe('-$1,234.56');
  expect(formatCents(290, 'en')).toBe('$2.90');
  // fr-FR uses a narrow no-break space before the symbol and as thousands separator.
  expect(formatCents(-123456, 'fr').replace(/\s/g, ' ')).toBe('-1 234,56 $');
  expect(formatCents(0, 'es')).toMatch(/0[.,]00/);
  expect(formatCents(100, 'xx')).toBe('$1.00'); // unknown language → English
});

it('reads ISO dates as calendar days, not UTC instants', () => {
  // new Date('2026-10-01') would be Sept 30 in New York; the helper avoids that.
  expect(formatDay('2026-10-01', 'en')).toBe('Oct 1');
  expect(formatDay('2026-10-01', 'en', true)).toBe('Oct 1, 2026');
  expect(formatDay('2026-10-03', 'fr')).toBe('3 oct.');
});
