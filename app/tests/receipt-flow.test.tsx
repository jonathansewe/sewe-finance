/**
 * The Receipt tab through the real routes with a fake API: scan → review →
 * cash expense; a card receipt linked to an existing charge; a photo the AI
 * couldn't read; and the translated errors.
 */

import { act, fireEvent, renderRouter, screen } from 'expo-router/testing-library';
import path from 'path';

import i18n from '@/i18n';
import type { Receipt, Transaction } from '@/lib/api';
import * as photos from '@/lib/photos';

import { error, forgetSession, installFakeApi, rememberSession, signedInRoutes } from './fakeApi';

jest.mock('@/lib/photos', () => ({
  ...jest.requireActual('@/lib/photos'),
  pickPhoto: jest.fn(),
}));
const pickPhoto = photos.pickPhoto as jest.Mock;

const APP_DIR = path.resolve(__dirname, '../app');

const PHOTO = {
  file: { name: 'r.jpg', blob: new Blob(['x'], { type: 'image/jpeg' }) },
  previewUri: 'blob:preview',
};

const CHARGE: Transaction = {
  id: 'tx-1',
  account_id: 'acc-1',
  posted_on: '2026-10-04',
  description: 'KEY FOOD #212',
  amount_cents: -4218,
  currency: 'USD',
  is_cash: false,
  category_id: null,
  category_source: null,
};

const DRAFT: Receipt = {
  id: 'rc-1',
  status: 'draft',
  merchant: 'Key Food',
  total_cents: 4218,
  purchased_on: '2026-10-03',
  payment_method: 'card',
  line_items: [],
  read_by_ai: true,
  candidates: [CHARGE],
};

const routes = (extra: Parameters<typeof signedInRoutes>[0] = {}) =>
  signedInRoutes({
    'GET /accounts': { status: 200, json: [] },
    'GET /transactions?page=1': { status: 200, json: { items: [], page: 1, has_more: false } },
    'GET /categories': { status: 200, json: [] },
    ...extra,
  });

beforeEach(async () => {
  await forgetSession();
  await rememberSession();
  pickPhoto.mockReset();
  pickPhoto.mockResolvedValue(PHOTO);
});

afterEach(async () => {
  await act(async () => {
    await i18n.changeLanguage('en');
  });
});

it('scans, lets you fix the fields, and adds a cash expense', async () => {
  const calls = installFakeApi(
    routes({
      'POST /receipts/scan': {
        status: 201,
        json: { ...DRAFT, payment_method: null, candidates: [] },
      },
      'PATCH /receipts/rc-1': (call) => ({
        status: 200,
        json: { ...DRAFT, ...(call.body as object), candidates: [] },
      }),
      'POST /receipts/rc-1/confirm': {
        status: 200,
        json: { receipt: { ...DRAFT, status: 'confirmed' }, transaction: null },
      },
    }),
  );
  await renderRouter(APP_DIR, { initialUrl: '/receipt' });

  await fireEvent.press(await screen.findByTestId('take-photo'));
  expect(await screen.findByTestId('receipt-note')).toHaveTextContent(/^Read by AI/);
  expect(screen.getByTestId('receipt-merchant').props.value).toBe('Key Food');
  expect(screen.getByTestId('receipt-total').props.value).toBe('42.18');
  expect(calls.find((c) => c.path === '/receipts/scan')?.body).toEqual({ image: 'r.jpg' });

  // Fix the total, pay by cash, and save.
  await fireEvent.changeText(screen.getByTestId('receipt-total'), '$41.80');
  await fireEvent.press(screen.getByTestId('receipt-method-cash'));
  await fireEvent.press(screen.getByTestId('add-cash'));

  expect(await screen.findByTestId('receipt-report')).toHaveTextContent(
    'Added Key Food ($41.80) to your cash expenses.',
  );
  const patch = calls.find((c) => c.method === 'PATCH');
  expect(patch?.body).toEqual({
    payment_method: 'cash',
    merchant: 'Key Food',
    total_cents: 4180,
    purchased_on: '2026-10-03',
  });
  expect(calls.find((c) => c.path === '/receipts/rc-1/confirm')?.body).toEqual({
    mode: 'cash',
    category_id: null,
  });
});

it('links a card receipt to the matching charge instead of adding an expense', async () => {
  const calls = installFakeApi(
    routes({
      'POST /receipts/scan': { status: 201, json: DRAFT },
      'PATCH /receipts/rc-1': { status: 200, json: DRAFT },
      'POST /receipts/rc-1/confirm': {
        status: 200,
        json: { receipt: { ...DRAFT, status: 'confirmed' }, transaction: CHARGE },
      },
    }),
  );
  await renderRouter(APP_DIR, { initialUrl: '/receipt' });

  await fireEvent.press(await screen.findByTestId('take-photo'));
  expect(await screen.findByText('KEY FOOD #212')).toBeTruthy();
  expect(screen.getByText('Best match')).toBeTruthy();

  await fireEvent.press(screen.getByTestId('match-0'));
  expect(await screen.findByTestId('receipt-report')).toHaveTextContent(/^Linked the receipt/);
  expect(calls.find((c) => c.path === '/receipts/rc-1/confirm')?.body).toEqual({
    mode: 'match',
    transaction_id: 'tx-1',
  });
});

it('says so when the AI could not read the photo, and refuses an incomplete cash receipt', async () => {
  const calls = installFakeApi(
    routes({
      'POST /receipts/scan': {
        status: 201,
        json: {
          ...DRAFT,
          merchant: null,
          total_cents: null,
          purchased_on: null,
          payment_method: null,
          read_by_ai: false,
          candidates: [],
        },
      },
    }),
  );
  await renderRouter(APP_DIR, { initialUrl: '/receipt' });

  await fireEvent.press(await screen.findByTestId('take-photo'));
  expect(await screen.findByTestId('receipt-note')).toHaveTextContent(/couldn't read/);
  await fireEvent.press(screen.getByTestId('add-cash'));
  expect(await screen.findByTestId('form-error')).toHaveTextContent(
    'A cash expense needs a store, a total and a date.',
  );
  // Nothing was sent: the form was checked first.
  expect(calls.some((c) => c.method === 'PATCH' || c.path.endsWith('/confirm'))).toBe(false);
});

it('shows translated errors for a refused camera and for the API', async () => {
  installFakeApi(
    routes({
      'GET /settings': { status: 200, json: { theme: 'system', language: 'fr' } },
      'POST /receipts/scan': error(415, 'image_type_unsupported'),
    }),
  );
  await renderRouter(APP_DIR, { initialUrl: '/receipt' });

  pickPhoto.mockRejectedValueOnce(new photos.PhotoPermissionError());
  await fireEvent.press(await screen.findByTestId('take-photo'));
  expect(await screen.findByTestId('form-error')).toHaveTextContent(/^SEWE ne peut pas utiliser l'appareil photo/);

  await fireEvent.press(screen.getByTestId('from-photos'));
  await screen.findByText('Utilisez une photo JPEG, PNG ou WebP.');
});
