/**
 * Settings through the real routes with a fake API: sessions (revoke),
 * passkeys (list/remove), recovery codes (TOTP gate, shown once), export on
 * native, the AI privacy sentence, and deleting the account.
 */

import { act, fireEvent, renderRouter, screen, waitFor } from 'expo-router/testing-library';
import path from 'path';

import i18n from '@/i18n';

import { error, forgetSession, installFakeApi, rememberSession, signedInRoutes } from './fakeApi';

const APP_DIR = path.resolve(__dirname, '../app');

const SESSIONS = [
  {
    id: 's1',
    device: 'This phone',
    created_at: '2026-10-01T10:00:00Z',
    last_seen_at: '2026-10-14T10:00:00Z',
    current: true,
  },
  {
    id: 's2',
    device: 'Old laptop',
    created_at: '2026-09-01T10:00:00Z',
    last_seen_at: '2026-09-20T10:00:00Z',
    current: false,
  },
];
const PASSKEYS = [
  { id: 'p1', label: 'My laptop', created_at: '2026-09-02T10:00:00Z', last_used_at: null },
];

const routes = (extra: Parameters<typeof signedInRoutes>[0] = {}) =>
  signedInRoutes({
    'GET /sessions': { status: 200, json: SESSIONS },
    'GET /auth/passkey': { status: 200, json: PASSKEYS },
    ...extra,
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

it('lists sessions, marks this device, and revokes another', async () => {
  const calls = installFakeApi(routes({ 'DELETE /sessions/s2': { status: 204 } }));
  await renderRouter(APP_DIR, { initialUrl: '/settings' });

  expect(await screen.findByText(/This phone · this device/)).toBeTruthy();
  expect(screen.queryByTestId('revoke-s1')).toBeNull(); // no button on this device
  await fireEvent.press(screen.getByTestId('revoke-s2'));
  await waitFor(() =>
    expect(calls.some((c) => c.method === 'DELETE' && c.path === '/sessions/s2')).toBe(true),
  );
});

it('removes a passkey', async () => {
  const calls = installFakeApi(routes({ 'DELETE /auth/passkey/p1': { status: 204 } }));
  await renderRouter(APP_DIR, { initialUrl: '/settings' });

  expect(await screen.findByText('My laptop')).toBeTruthy();
  await fireEvent.press(screen.getByTestId('remove-passkey-p1'));
  await waitFor(() =>
    expect(calls.some((c) => c.path === '/auth/passkey/p1' && c.method === 'DELETE')).toBe(true),
  );
});

it('recovery codes: asks for a code, then shows the new ones once', async () => {
  const calls = installFakeApi(
    routes({
      'POST /auth/recovery/regenerate': {
        status: 200,
        json: { recovery_codes: ['AAAA-1111', 'BBBB-2222'] },
      },
    }),
  );
  await renderRouter(APP_DIR, { initialUrl: '/settings' });

  await fireEvent.press(await screen.findByTestId('recovery-start'));
  await fireEvent.changeText(screen.getByTestId('recovery-totp'), '123 456');
  await fireEvent.press(screen.getByTestId('recovery-make'));

  expect(await screen.findByText('AAAA-1111')).toBeTruthy();
  expect(calls.find((c) => c.path === '/auth/recovery/regenerate')?.body).toEqual({
    totp_code: '123456',
  });
  await fireEvent.press(screen.getByTestId('recovery-done'));
  expect(screen.queryByText('AAAA-1111')).toBeNull();
});

it('a wrong authenticator code shows an error and no codes', async () => {
  installFakeApi(routes({ 'POST /auth/recovery/regenerate': error(401, 'invalid_totp') }));
  await renderRouter(APP_DIR, { initialUrl: '/settings' });

  await fireEvent.press(await screen.findByTestId('recovery-start'));
  await fireEvent.changeText(screen.getByTestId('recovery-totp'), '000000');
  await fireEvent.press(screen.getByTestId('recovery-make'));

  await waitFor(() => expect(screen.getByTestId('form-error')).toBeTruthy());
  expect(screen.queryByTestId('new-recovery-codes')).toBeNull();
});

it('export is web-only on native', async () => {
  installFakeApi(routes());
  await renderRouter(APP_DIR, { initialUrl: '/settings' });

  await fireEvent.press(await screen.findByTestId('export-all'));
  expect(await screen.findByTestId('form-error')).toBeTruthy();
});

it('shows the AI privacy sentence in French', async () => {
  installFakeApi(routes());
  await renderRouter(APP_DIR, { initialUrl: '/settings' });
  await act(async () => {
    await i18n.changeLanguage('fr');
  });
  expect(await screen.findByTestId('ai-privacy')).toHaveTextContent(
    /ne quittent jamais nos serveurs/,
  );
});

it('delete account needs the password, then signs out', async () => {
  const calls = installFakeApi(routes({ 'DELETE /me': { status: 204 } }));
  await renderRouter(APP_DIR, { initialUrl: '/settings' });

  await fireEvent.press(await screen.findByTestId('delete-start'));
  expect(screen.getByTestId('delete-confirm').props.accessibilityState?.disabled).toBeTruthy();
  await fireEvent.changeText(screen.getByTestId('delete-password'), 'hunter2hunter2');
  await fireEvent.press(screen.getByTestId('delete-confirm'));

  await waitFor(() =>
    expect(calls.find((c) => c.method === 'DELETE' && c.path === '/me')?.body).toEqual({
      password: 'hunter2hunter2',
    }),
  );
  await waitFor(() => expect(screen.queryByTestId('delete-start')).toBeNull()); // back at sign-in
});

it('a wrong password keeps the account and shows an error', async () => {
  installFakeApi(routes({ 'DELETE /me': error(401, 'invalid_credentials') }));
  await renderRouter(APP_DIR, { initialUrl: '/settings' });

  await fireEvent.press(await screen.findByTestId('delete-start'));
  await fireEvent.changeText(screen.getByTestId('delete-password'), 'wrongwrongwrong');
  await fireEvent.press(screen.getByTestId('delete-confirm'));

  await waitFor(() => expect(screen.getByTestId('form-error')).toBeTruthy());
  expect(screen.getByTestId('delete-start')).toBeTruthy();
});
