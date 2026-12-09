/** The privacy policy is public (no sign-in) and links from sign-in. */

import { fireEvent, renderRouter, screen } from 'expo-router/testing-library';
import path from 'path';

import { forgetSession, installFakeApi } from './fakeApi';

const APP_DIR = path.resolve(__dirname, '../app');

beforeEach(async () => {
  await forgetSession();
});

it('can be read while signed out, from the sign-in link', async () => {
  installFakeApi({
    'POST /auth/refresh': { status: 401, json: { error: { code: 'x', message: 'x' } } },
  });
  await renderRouter(APP_DIR, { initialUrl: '/sign-in' });

  await fireEvent.press(await screen.findByTestId('privacy-link'));
  expect(await screen.findByText('What this app is')).toBeTruthy();
  expect(screen.getByText(/never leave our servers/)).toBeTruthy();
});

it('opens directly at /privacy with no account', async () => {
  installFakeApi({});
  await renderRouter(APP_DIR, { initialUrl: '/privacy' });
  expect(await screen.findByText('Privacy policy')).toBeTruthy();
});
