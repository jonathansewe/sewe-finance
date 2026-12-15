/**
 * Multi-currency on screen (M12): one total per currency on Home, never a
 * sum across them, and a currency switcher on Reports when there are two+.
 */

import { act, fireEvent, renderRouter, screen } from 'expo-router/testing-library';
import path from 'path';

import i18n from '@/i18n';
import type { Account } from '@/lib/api';
import { todayIso } from '@/lib/dates';

import { forgetSession, installFakeApi, rememberSession, signedInRoutes } from './fakeApi';

const APP_DIR = path.resolve(__dirname, '../app');
const TODAY = todayIso();

const account = (over: Partial<Account>): Account => ({
  id: 'acc-1',
  nickname: 'Chase',
  institution_name: null,
  type: 'checking',
  last4: null,
  import_format: 'csv',
  currency: 'USD',
  current_balance_cents: 0,
  balance_source: 'transactions',
  balance_as_of: null,
  transaction_count: 3,
  ...over,
});

beforeEach(async () => {
  await forgetSession();
  await rememberSession();
});

afterEach(async () => {
  await act(async () => {
    await i18n.changeLanguage('en');
  });
});

it('home shows one total per currency and never adds them up', async () => {
  installFakeApi(
    signedInRoutes({
      'GET /accounts': {
        status: 200,
        json: [
          account({ current_balance_cents: 125050 }),
          account({ id: 'acc-2', nickname: 'Ecobank', currency: 'XOF', current_balance_cents: 427500 }),
          account({ id: 'acc-3', nickname: 'Wave', currency: 'XOF', current_balance_cents: 2500 }),
        ],
      },
      'GET /transactions?page=1': {
        status: 200,
        json: {
          items: [
            {
              id: 't1',
              account_id: 'acc-2',
              posted_on: '2026-10-05',
              description: 'ORANGE MONEY',
              amount_cents: -15000,
              currency: 'XOF',
              is_cash: false,
              category_id: null,
              category_source: null,
            },
          ],
          page: 1,
          has_more: false,
        },
      },
    }),
  );
  await renderRouter(APP_DIR, { initialUrl: '/' });
  expect(await screen.findByTestId('total-balance')).toHaveTextContent('$1,250.50');
  expect(screen.getByTestId('total-balance-XOF')).toHaveTextContent('F CFA 430,000');
  expect(screen.getByText('F CFA 427,500')).toBeTruthy(); // the Ecobank tile
  expect(screen.getByText('-F CFA 15,000')).toBeTruthy(); // the row, in its own currency
});

function summary(currency: string, spent: number) {
  return {
    status: 200,
    json: {
      start: '2026-10-01',
      end: '2026-10-31',
      currency,
      spent_cents: spent,
      income_cents: 0,
      net_cents: -spent,
      transaction_count: 1,
    },
  };
}

function reportRoutes(currency: string, spent: number) {
  const q = `period=month&on=${TODAY}${currency === 'USD' ? '' : `&currency=${currency}`}`;
  const range = { start: '2026-10-01', end: '2026-10-31', currency };
  return {
    [`GET /reports/summary?${q}`]: summary(currency, spent),
    [`GET /reports/by-category?${q}`]: {
      status: 200,
      json: { ...range, total_spent_cents: spent, items: [] },
    },
    [`GET /reports/trend?${q}&count=6`]: { status: 200, json: { currency, items: [] } },
    [`GET /reports/top-merchants?${q}`]: { status: 200, json: { ...range, items: [] } },
  };
}

it('reports switch between currencies and format each in its own', async () => {
  const calls = installFakeApi(
    signedInRoutes({
      'GET /categories': { status: 200, json: [] },
      'GET /reports/currencies': { status: 200, json: { items: ['USD', 'XOF'] } },
      'GET /reports/subscriptions': { status: 200, json: [] },
      'GET /reports/subscriptions?currency=XOF': { status: 200, json: [] },
      ...reportRoutes('USD', 13011),
      ...reportRoutes('XOF', 22500),
    }),
  );
  await renderRouter(APP_DIR, { initialUrl: '/reports' });
  expect(await screen.findByTestId('spent-total')).toHaveTextContent('$130.11');
  await fireEvent.press(await screen.findByTestId('report-currency-XOF'));
  expect(await screen.findByText('F CFA 22,500')).toBeTruthy();
  expect(calls.some((c) => c.path === `/reports/summary?period=month&on=${TODAY}&currency=XOF`)).toBe(
    true,
  );
});

it('someone with only franc accounts lands on francs, with no switcher', async () => {
  installFakeApi(
    signedInRoutes({
      'GET /categories': { status: 200, json: [] },
      'GET /reports/currencies': { status: 200, json: { items: ['XOF'] } },
      'GET /reports/subscriptions?currency=XOF': { status: 200, json: [] },
      ...reportRoutes('USD', 0),
      ...reportRoutes('XOF', 22500),
    }),
  );
  await renderRouter(APP_DIR, { initialUrl: '/reports' });
  expect(await screen.findByText('F CFA 22,500')).toBeTruthy();
  expect(screen.queryByTestId('report-currency')).toBeNull();
});
