/** Cents and dates are formatted per language, with no time-zone shift. */

import { formatCents, formatDay, formatMoney, parseDollars, parseIsoDate } from '@/lib/money';

it('formats cents in each language', () => {
  expect(formatCents(-123456, 'en')).toBe('-$1,234.56');
  expect(formatCents(290, 'en')).toBe('$2.90');
  // fr-FR uses a narrow no-break space before the symbol and as thousands separator.
  expect(formatCents(-123456, 'fr').replace(/\s/g, ' ')).toBe('-1 234,56 $');
  expect(formatCents(0, 'es')).toMatch(/0[.,]00/);
  expect(formatCents(100, 'xx')).toBe('$1.00'); // unknown language → English
});

it('formats euros and CFA francs from minor units (M12)', () => {
  const plain = (text: string) => text.replace(/\s/g, ' ');
  expect(formatMoney(-123456, 'EUR', 'en')).toBe('-€1,234.56');
  expect(plain(formatMoney(-123456, 'EUR', 'fr'))).toBe('-1 234,56 €');
  // The franc has no decimals: 1500 is 1,500 francs, not 15.00.
  expect(plain(formatMoney(1500, 'XOF', 'en'))).toBe('F CFA 1,500');
  expect(plain(formatMoney(-1500, 'XOF', 'fr'))).toBe('-1 500 F CFA');
  expect(formatMoney(1500, 'XOF', 'es')).not.toContain('XOF'); // "F CFA" in every language
  expect(formatMoney(-123456, 'USD', 'en')).toBe(formatCents(-123456, 'en'));
});

it('reads ISO dates as calendar days, not UTC instants', () => {
  // new Date('2026-10-01') would be Sept 30 in New York; the helper avoids that.
  expect(formatDay('2026-10-01', 'en')).toBe('Oct 1');
  expect(formatDay('2026-10-01', 'en', true)).toBe('Oct 1, 2026');
  expect(formatDay('2026-10-03', 'fr')).toBe('3 oct.');
});

describe('parseDollars', () => {
  it.each([
    ['12', 1200],
    ['12.5', 1250],
    ['$1,234.56', 123456],
    ['12,34', 1234], // decimal comma (French, Spanish)
    ['1.234,56', 123456],
    [' 0.99 ', 99],
  ])('reads %s as %i cents', (text, cents) => {
    expect(parseDollars(text)).toBe(cents);
  });

  it.each(['', 'abc', '0', '0.00', '-5', '1.234', '12.3.4', '1e3', '1000000'])(
    'refuses %j',
    (text) => {
      expect(parseDollars(text)).toBeNull();
    },
  );
});

describe('parseIsoDate', () => {
  it('accepts real dates, including leap day', () => {
    expect(parseIsoDate('2026-10-31')).toBe('2026-10-31');
    expect(parseIsoDate('2028-02-29')).toBe('2028-02-29');
  });
  it('refuses impossible or differently written dates', () => {
    for (const bad of ['2026-02-30', '2027-02-29', '10/31/2026', '2026-1-5', '', 'tomorrow']) {
      expect(parseIsoDate(bad)).toBeNull();
    }
  });
});
