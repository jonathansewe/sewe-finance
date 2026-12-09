/**
 * The Reports screen with a fake API: totals, the category chart, trend,
 * merchants, subscriptions, period pills and stepping, and exports.
 */

import { act, fireEvent, renderRouter, screen } from 'expo-router/testing-library';
import path from 'path';

import i18n from '@/i18n';
import { shift, todayIso } from '@/lib/dates';

import { forgetSession, installFakeApi, rememberSession, signedInRoutes } from './fakeApi';

const APP_DIR = path.resolve(__dirname, '../app');
const TODAY = todayIso();

function reportRoutes(on: string, period = 'month') {
  const q = `period=${period}&on=${on}`;
  return {
    [`GET /reports/summary?${q}`]: {
      status: 200,
      json: { start: '2026-10-01', end: '2026-10-31', spent_cents: 13011, income_cents: 124000, net_cents: 110989, transaction_count: 11 },
    },
    [`GET /reports/by-category?${q}`]: {
      status: 200,
      json: {
        start: '2026-10-01',
        end: '2026-10-31',
        total_spent_cents: 13011,
        items: [
          { category_id: 'c-groceries', spent_cents: 4218, count: 1 },
          { category_id: null, spent_cents: 3120, count: 1 },
        ],
      },
    },
    [`GET /reports/trend?${q}&count=6`]: {
      status: 200,
      json: { items: [{ start: '2026-09-01', end: '2026-09-30', spent_cents: 4199, income_cents: 100000 }] },
    },
    [`GET /reports/top-merchants?${q}`]: {
      status: 200,
      json: { start: '2026-10-01', end: '2026-10-31', items: [{ merchant: 'key food', spent_cents: 4218, count: 1 }] },
    },
  };
}

const ROUTES = {
  'GET /categories': {
    status: 200,
    json: [{ id: 'c-groceries', builtin: true, key: 'groceries', name: null, kind: 'expense', color: '#22C55E' }],
  },
  'GET /reports/subscriptions': {
    status: 200,
    json: [
      {
        merchant: 'spotify usa',
        description: 'SPOTIFY USA',
        typical_amount_cents: 1199,
        cadence_days: 30,
        last_seen_on: '2026-10-15',
        next_expected_on: '2026-11-14',
        count: 2,
      },
    ],
  },
};

beforeEach(async () => {
  await forgetSession();
  await rememberSession();
});

afterEach(async () => {
  await act(async () => {
    await i18n.changeLanguage('en');
  });
});

it('shows the month: total, income and net, chart, trend, merchants, subscriptions', async () => {
  installFakeApi(signedInRoutes({ ...ROUTES, ...reportRoutes(TODAY) }));
  await renderRouter(APP_DIR, { initialUrl: '/reports' });
  expect(await screen.findByTestId('spent-total')).toHaveTextContent('$130.11');
  expect(screen.getByTestId('income-net')).toHaveTextContent('Income $1,240.00 · Net $1,109.89');
  expect(screen.getByTestId('period-label')).toHaveTextContent('October 2026');
  expect(screen.getByTestId('by-category')).toHaveProp(
    'accessibilityLabel',
    'Groceries $42.18, Uncategorized $31.20',
  );
  expect(screen.getByTestId('by-category-bar-c-groceries')).toBeTruthy();
  expect(screen.getByText('key food')).toBeTruthy();
  expect(screen.getByText('SPOTIFY USA')).toBeTruthy();
  expect(screen.getByText('Every 30 days · next Nov 14')).toBeTruthy();
});

it('changes period and steps back one month', async () => {
  const back = shift(TODAY, 'month', -1);
  const calls = installFakeApi(
    signedInRoutes({ ...ROUTES, ...reportRoutes(TODAY), ...reportRoutes(back), ...reportRoutes(TODAY, 'week') }),
  );
  await renderRouter(APP_DIR, { initialUrl: '/reports' });
  await screen.findByTestId('spent-total');
  await fireEvent.press(screen.getByTestId('previous'));
  await screen.findByTestId('spent-total');
  expect(calls.some((c) => c.path === `/reports/summary?period=month&on=${back}`)).toBe(true);
  await fireEvent.press(screen.getByTestId('period-week'));
  await screen.findByTestId('spent-total');
  expect(calls.some((c) => c.path === `/reports/summary?period=week&on=${TODAY}`)).toBe(true);
});

it('exports are web-only for now, with a translated message on the phone', async () => {
  installFakeApi(signedInRoutes({ ...ROUTES, ...reportRoutes(TODAY) }));
  await renderRouter(APP_DIR, { initialUrl: '/reports' });
  await fireEvent.press(await screen.findByTestId('export-csv'));
  expect(await screen.findByTestId('form-error')).toHaveTextContent(
    'Exports are available in the web app for now.',
  );
});
