/**
 * M4 in the app with a fake API: category chips, correcting a row, the
 * "Apply to all from this merchant?" rule, creating a category, select
 * mode bulk moves, and the Uncategorized filter.
 */

import { act, fireEvent, renderRouter, screen } from 'expo-router/testing-library';
import path from 'path';

import i18n from '@/i18n';
import type { Category, Transaction } from '@/lib/api';

import { forgetSession, installFakeApi, rememberSession, signedInRoutes } from './fakeApi';

const APP_DIR = path.resolve(__dirname, '../app');

const CATEGORIES: Category[] = [
  { id: 'c-transport', builtin: true, key: 'transport', name: null, kind: 'expense', color: '#0EA5E9' },
  { id: 'c-travel', builtin: true, key: 'travel', name: null, kind: 'expense', color: '#06B6D4' },
  { id: 'c-mom', builtin: false, key: null, name: 'Mom', kind: 'transfer', color: '#2340D3' },
];

const tx = (id: string, description: string, category_id: string | null): Transaction => ({
  id,
  account_id: 'acc-1',
  posted_on: '2026-10-03',
  description,
  amount_cents: -290,
  currency: 'USD',
  is_cash: false,
  category_id,
  category_source: category_id ? 'rule' : null,
});

const ROWS = [
  tx('t1', 'MTA*NYCT PAYGO', 'c-transport'),
  tx('t2', 'MTA*NYCT PAYGO', 'c-transport'),
  tx('t3', 'Zelle payment to JANE DOE', null),
];

beforeEach(async () => {
  await forgetSession();
  await rememberSession();
});

afterEach(async () => {
  await act(async () => {
    await i18n.changeLanguage('en');
  });
});

function routes(extra: Parameters<typeof signedInRoutes>[0] = {}) {
  return signedInRoutes({
    'GET /categories': { status: 200, json: CATEGORIES },
    'GET /transactions?page=1': { status: 200, json: { items: ROWS, page: 1, has_more: false } },
    'GET /transactions?page=1&category=none': {
      status: 200,
      json: { items: [ROWS[2]], page: 1, has_more: false },
    },
    ...extra,
  });
}

it('shows translated chips and fixes one row, then applies it to the merchant', async () => {
  const calls = installFakeApi(
    routes({
      'PATCH /transactions/t1': {
        status: 200,
        json: {
          transaction: { ...ROWS[0], category_id: 'c-travel', category_source: 'user' },
          rule_suggestion: { match_type: 'contains', pattern: 'mta*nyct paygo', matching_count: 1 },
        },
      },
      'POST /category-rules': { status: 201, json: { recategorized: 1 } },
    }),
  );
  await renderRouter(APP_DIR, { initialUrl: '/transactions' });
  expect((await screen.findAllByText('Transport')).length).toBe(2);
  // Once on the filter chip, once on the Zelle row's chip.
  expect(screen.getAllByText('Uncategorized')).toHaveLength(2);

  await fireEvent.press(screen.getByTestId('tx-t1'));
  await fireEvent.press(await screen.findByTestId('pick-c-travel'));

  expect(await screen.findByText('Apply to all from this merchant?')).toBeTruthy();
  expect(screen.getByText(/1 other transactions match "mta\*nyct paygo"/)).toBeTruthy();
  await fireEvent.press(screen.getByTestId('apply-yes'));
  expect(await screen.findByTestId('notice')).toHaveTextContent('Saved. 1 more transactions moved.');

  expect(calls.find((c) => c.method === 'PATCH')?.body).toEqual({ category_id: 'c-travel' });
  expect(calls.find((c) => c.path === '/category-rules')?.body).toEqual({
    match_type: 'contains',
    pattern: 'mta*nyct paygo',
    category_id: 'c-travel',
  });
});

it('creates a new category from the picker and uses it', async () => {
  const calls = installFakeApi(
    routes({
      'POST /categories': {
        status: 201,
        json: { id: 'c-new', builtin: false, key: null, name: 'Gym', kind: 'expense', color: '#2340D3' },
      },
      'PATCH /transactions/t3': {
        status: 200,
        json: { transaction: { ...ROWS[2], category_id: 'c-new' }, rule_suggestion: null },
      },
    }),
  );
  await renderRouter(APP_DIR, { initialUrl: '/transactions' });
  await fireEvent.press(await screen.findByTestId('tx-t3'));
  await fireEvent.changeText(await screen.findByTestId('new-category'), 'Gym');
  await fireEvent.press(screen.getByTestId('create-category'));
  await screen.findByTestId('tx-t3');
  expect(calls.find((c) => c.path === '/categories' && c.method === 'POST')?.body).toEqual({
    name: 'Gym',
    kind: 'expense',
  });
  expect(calls.find((c) => c.path === '/transactions/t3')?.body).toEqual({ category_id: 'c-new' });
  expect(screen.queryByText('Apply to all from this merchant?')).toBeNull();
});

it('moves several selected rows at once', async () => {
  const calls = installFakeApi(
    routes({ 'POST /transactions/bulk-categorize': { status: 200, json: { updated: 2 } } }),
  );
  await renderRouter(APP_DIR, { initialUrl: '/transactions' });
  await fireEvent.press(await screen.findByTestId('select-mode'));
  await fireEvent.press(screen.getByTestId('tx-t1'));
  await fireEvent.press(screen.getByTestId('tx-t3'));
  expect(screen.getByTestId('tx-t1')).toBeChecked();
  await fireEvent.press(screen.getByTestId('move-selected'));
  await fireEvent.press(await screen.findByTestId('pick-c-mom'));
  expect(await screen.findByTestId('notice')).toHaveTextContent('2 transactions moved.');
  expect(calls.find((c) => c.path === '/transactions/bulk-categorize')?.body).toEqual({
    transaction_ids: ['t1', 't3'],
    category_id: 'c-mom',
  });
});

it('filters to Uncategorized rows', async () => {
  const calls = installFakeApi(routes());
  await renderRouter(APP_DIR, { initialUrl: '/transactions' });
  await screen.findByTestId('tx-t1');
  await fireEvent.press(screen.getByTestId('filter-none'));
  await screen.findByTestId('tx-t3');
  expect(screen.queryByTestId('tx-t1')).toBeNull();
  expect(calls.some((c) => c.path === '/transactions?page=1&category=none')).toBe(true);
});

it('built-ins follow the account language', async () => {
  // The app takes the language from the account's settings (M2).
  installFakeApi(routes({ 'GET /settings': { status: 200, json: { theme: 'system', language: 'es' } } }));
  await renderRouter(APP_DIR, { initialUrl: '/transactions' });
  expect((await screen.findAllByText('Transporte')).length).toBe(2);
  expect(screen.getAllByText('Sin categoría')).toHaveLength(2);
});
