/**
 * Import a statement through the real routes with a fake API: create an
 * account, preview with duplicate flags, confirm, see the report; the
 * column-mapping step; and translated errors such as the format lock.
 */

import { act, fireEvent, renderRouter, screen } from 'expo-router/testing-library';
import path from 'path';

import i18n from '@/i18n';
import type { Account, PreviewReady } from '@/lib/api';

import { error, forgetSession, installFakeApi, rememberSession, signedInRoutes } from './fakeApi';

jest.mock('@/lib/files', () => ({
  ...jest.requireActual('@/lib/files'),
  // A Blob, like the web picker gives (jest's FormData is Node's, not React Native's).
  pickStatement: jest.fn(async () => ({
    name: 'oct.csv',
    blob: new Blob(['Date,Description,Amount\n'], { type: 'text/csv' }),
  })),
}));

const APP_DIR = path.resolve(__dirname, '../app');

const ACCOUNT: Account = {
  id: 'acc-1',
  nickname: 'Everyday',
  institution_name: null,
  type: 'checking',
  last4: null,
  import_format: null,
  currency: 'USD',
  current_balance_cents: 0,
  balance_source: 'transactions',
  balance_as_of: null,
  transaction_count: 0,
};

const PREVIEW: PreviewReady = {
  status: 'ready',
  import_id: 'imp-1',
  file_type: 'csv',
  row_count: 3,
  new_count: 2,
  duplicate_count: 1,
  already_imported_on: null,
  detected_last4: null,
  rows: [
    { posted_on: '2026-10-03', description: 'MTA*NYCT PAYGO', amount_cents: -290, is_duplicate: true, category_id: null },
    { posted_on: '2026-10-03', description: 'MTA*NYCT PAYGO', amount_cents: -290, is_duplicate: false, category_id: null },
    { posted_on: '2026-10-05', description: 'PAYROLL', amount_cents: 124000, is_duplicate: false, category_id: null },
  ],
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

it('empty home → new account → preview → confirm → report', async () => {
  let accounts: Account[] = [];
  const calls = installFakeApi(
    signedInRoutes({
      'GET /accounts': () => ({ status: 200, json: accounts }),
      'GET /transactions?page=1': { status: 200, json: { items: [], page: 1, has_more: false } },
      'POST /accounts': (call) => {
        accounts = [{ ...ACCOUNT, ...(call.body as object) }];
        return { status: 201, json: accounts[0] };
      },
      'POST /imports/preview': { status: 200, json: PREVIEW },
      'POST /imports/imp-1/confirm': () => {
        accounts = [{ ...accounts[0], transaction_count: 2, current_balance_cents: 123710 }];
        return {
          status: 200,
          json: { import_id: 'imp-1', imported: 2, skipped_duplicates: 1, account: accounts[0] },
        };
      },
    }),
  );
  const router = await renderRouter(APP_DIR, { initialUrl: '/' });

  await fireEvent.press(await screen.findByTestId('import-start'));
  expect(router.getPathname()).toBe('/import');

  await fireEvent.changeText(await screen.findByTestId('account-name'), 'Everyday');
  await fireEvent.press(screen.getByTestId('account-type-credit'));
  await fireEvent.press(screen.getByTestId('choose-file'));
  expect(await screen.findByText('File: oct.csv')).toBeTruthy();
  await fireEvent.press(screen.getByTestId('preview'));

  expect(await screen.findByTestId('preview-counts')).toHaveTextContent(
    'New: 2 · Already imported: 1',
  );
  expect(screen.getAllByText('Already imported')).toHaveLength(1); // the duplicate's badge
  expect(screen.getByText('+$1,240.00')).toBeTruthy();

  await fireEvent.press(screen.getByText('Import 2 new transactions'));
  expect(await screen.findByTestId('import-report')).toHaveTextContent(
    '2 imported, 1 skipped as duplicates.',
  );

  // Back home and in again: a fresh form, not the previous report.
  await fireEvent.press(screen.getByText('Back to accounts'));
  await fireEvent.press(await screen.findByTestId('import-more'));
  expect(await screen.findByTestId('choose-file')).toBeTruthy();
  expect(screen.queryByTestId('import-report')).toBeNull();

  const created = calls.find((c) => c.method === 'POST' && c.path === '/accounts');
  expect(created?.body).toEqual({ nickname: 'Everyday', type: 'credit', currency: 'USD' });
  const upload = calls.find((c) => c.path === '/imports/preview');
  expect(upload?.body).toEqual({ file: 'oct.csv', account_id: 'acc-1' });
  // Uploads are not /auth/* calls, so no cookies are sent with them.
  expect(upload?.credentials).toBe('omit');
});

it('asks for the columns when the API needs a mapping, then sends it', async () => {
  const calls = installFakeApi(
    signedInRoutes({
      'GET /accounts': { status: 200, json: [ACCOUNT] },
      'POST /imports/preview': (call) =>
        (call.body as { mapping?: string }).mapping
          ? { status: 200, json: PREVIEW }
          : {
              status: 200,
              json: {
                status: 'mapping_required',
                columns: ['Date', 'Libellé', 'Montant'],
                sample: [['03/04/2026', 'CARREFOUR', '-12,50']],
                suggested: {
                  date_column: 0,
                  description_column: 1,
                  date_format: '%m/%d/%Y',
                  amount_column: 2,
                  debit_column: null,
                  credit_column: null,
                  balance_column: null,
                  negate: false,
                },
                date_formats: ['%Y-%m-%d', '%m/%d/%Y', '%d/%m/%Y'],
              },
            },
    }),
  );
  await renderRouter(APP_DIR, { initialUrl: '/import' });
  await fireEvent.press(await screen.findByTestId('choose-file'));
  await fireEvent.press(await screen.findByTestId('preview'));

  expect(await screen.findByText('Which column is which?')).toBeTruthy();
  await fireEvent.press(screen.getByTestId('map-format-%d/%m/%Y')); // shown as 31/10/2026
  await fireEvent.press(screen.getByTestId('preview-mapped'));
  expect(await screen.findByTestId('preview-counts')).toBeTruthy();

  const mapped = calls.filter((c) => c.path === '/imports/preview')[1];
  const sent = JSON.parse((mapped.body as { mapping: string }).mapping);
  expect(sent).toMatchObject({ date_format: '%d/%m/%Y', amount_column: 2, description_column: 1 });
});

it('shows the format lock and unreadable rows as translated messages', async () => {
  let reply = error(409, 'account_format_locked');
  installFakeApi(
    signedInRoutes({
      'GET /accounts': { status: 200, json: [{ ...ACCOUNT, import_format: 'ofx' }] },
      'POST /imports/preview': () => reply,
    }),
  );
  await renderRouter(APP_DIR, { initialUrl: '/import' });
  await fireEvent.press(await screen.findByTestId('choose-file'));

  reply = {
    status: 409,
    json: { error: { code: 'account_format_locked', message: '', details: { format: 'OFX' } } },
  };
  await fireEvent.press(await screen.findByTestId('preview'));
  expect(await screen.findByTestId('form-error')).toHaveTextContent(
    'This account only takes OFX files. Use a separate account for this file.',
  );

  reply = { status: 422, json: { error: { code: 'csv_row_invalid', message: '', details: { row: 7 } } } };
  await fireEvent.press(screen.getByTestId('preview'));
  expect(await screen.findByText("Row 7 of the file couldn't be read. Check it and try again.")).toBeTruthy();
});

it('home shows the total, account tiles and recent transactions', async () => {
  installFakeApi(
    signedInRoutes({
      'GET /accounts': {
        status: 200,
        json: [
          { ...ACCOUNT, current_balance_cents: 253125, transaction_count: 4, balance_source: 'statement', balance_as_of: '2026-10-31' },
          { ...ACCOUNT, id: 'acc-2', nickname: 'Card', last4: '4321', current_balance_cents: -10644, transaction_count: 2 },
        ],
      },
      'GET /transactions?page=1': {
        status: 200,
        json: {
          items: [
            { id: 't1', account_id: 'acc-2', posted_on: '2026-10-21', description: 'MACYS HERALD SQ', amount_cents: -8999, is_cash: false },
          ],
          page: 1,
          has_more: false,
        },
      },
    }),
  );
  await renderRouter(APP_DIR, { initialUrl: '/' });
  expect(await screen.findByTestId('total-balance')).toHaveTextContent('$2,424.81');
  expect(screen.getByText('Card ··4321')).toBeTruthy();
  expect(screen.getByText('Statement balance on Oct 31')).toBeTruthy();
  expect(screen.getByText('MACYS HERALD SQ')).toBeTruthy();
  expect(screen.getByText('-$89.99')).toBeTruthy();
});
