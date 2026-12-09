/**
 * The chat tab through the real routes with a fake API: history, a suggestion
 * chip, a verified answer, the "couldn't verify" turn, a server-side error
 * event, a daily limit, and clearing.
 */

import { act, fireEvent, renderRouter, screen } from 'expo-router/testing-library';
import path from 'path';

import i18n from '@/i18n';
import type { ChatMessage } from '@/lib/api';

import { error, forgetSession, installFakeApi, rememberSession, signedInRoutes } from './fakeApi';

const APP_DIR = path.resolve(__dirname, '../app');

const sse = (...events: object[]) => events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join('');
const message = (
  id: string,
  role: 'user' | 'assistant',
  content: string,
  status: 'ok' | 'unverified' = 'ok',
): ChatMessage => ({
  id,
  role,
  content,
  status,
  created_at: '2026-10-14T12:00:00Z',
});

const routes = (extra: Parameters<typeof signedInRoutes>[0] = {}) =>
  signedInRoutes({
    'GET /accounts': { status: 200, json: [] },
    'GET /transactions?page=1': { status: 200, json: { items: [], page: 1, has_more: false } },
    'GET /chat/history': { status: 200, json: { items: [] } },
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

it('a suggestion chip asks the question and shows the verified answer', async () => {
  const calls = installFakeApi(
    routes({
      'POST /chat': {
        status: 200,
        text: sse(
          { type: 'tool', name: 'get_period_summary' },
          { type: 'answer', text: 'This month you spent $130.11.' },
          { type: 'done' },
        ),
      },
    }),
  );
  await renderRouter(APP_DIR, { initialUrl: '/chat' });

  expect(await screen.findByText('Ask about your money')).toBeTruthy();
  await fireEvent.press(screen.getByTestId('suggest-spentThisMonth'));

  expect(await screen.findByText('This month you spent $130.11.')).toBeTruthy();
  expect(screen.getByText('How much did I spend this month?')).toBeTruthy(); // my bubble
  expect(screen.queryByText('Ask about your money')).toBeNull();
  expect(calls.find((c) => c.path === '/chat')?.body).toEqual({
    message: 'How much did I spend this month?',
  });
  // The educational notice is always on screen.
  expect(screen.getByText(/Educational information only/)).toBeTruthy();
});

it('typing a question and sending it works too, and the field empties', async () => {
  installFakeApi(
    routes({
      'POST /chat': {
        status: 200,
        text: sse({ type: 'answer', text: 'Hello!' }, { type: 'done' }),
      },
    }),
  );
  await renderRouter(APP_DIR, { initialUrl: '/chat' });
  const input = await screen.findByTestId('chat-input');
  await fireEvent.changeText(input, 'hello');
  await fireEvent.press(screen.getByTestId('chat-send'));
  expect(await screen.findByText('Hello!')).toBeTruthy();
  expect(screen.getByTestId('chat-input').props.value).toBe('');
});

it('shows saved history, and clears it', async () => {
  installFakeApi(
    routes({
      'GET /chat/history': {
        status: 200,
        json: {
          items: [message('1', 'user', 'How much?'), message('2', 'assistant', 'You spent $5.00.')],
        },
      },
      'DELETE /chat/history': { status: 204 },
    }),
  );
  await renderRouter(APP_DIR, { initialUrl: '/chat' });
  expect(await screen.findByText('You spent $5.00.')).toBeTruthy();
  await fireEvent.press(screen.getByTestId('chat-clear'));
  expect(await screen.findByText('Ask about your money')).toBeTruthy();
});

it('an unverified answer shows the translated warning and a way to Reports', async () => {
  installFakeApi(
    routes({
      'GET /chat/history': {
        status: 200,
        json: {
          items: [message('1', 'user', 'How much?'), message('2', 'assistant', '', 'unverified')],
        },
      },
      'GET /settings': { status: 200, json: { theme: 'system', language: 'fr' } },
    }),
  );
  await renderRouter(APP_DIR, { initialUrl: '/chat' });
  expect(
    await screen.findByText("Je n'ai pas pu vérifier ce chiffre. Consultez l'écran Rapports."),
  ).toBeTruthy();
  expect(screen.getByLabelText('Ouvrir Rapports')).toBeTruthy();
});

it('an error event from the stream is shown in the user language', async () => {
  installFakeApi(
    routes({
      'POST /chat': {
        status: 200,
        text: sse({ type: 'error', code: 'ai_unavailable' }, { type: 'done' }),
      },
    }),
  );
  await renderRouter(APP_DIR, { initialUrl: '/chat' });
  await fireEvent.changeText(await screen.findByTestId('chat-input'), 'hello');
  await fireEvent.press(screen.getByTestId('chat-send'));
  expect(await screen.findByTestId('form-error')).toHaveTextContent(
    /^The AI isn't available right now/,
  );
  expect(screen.queryAllByTestId('bubble-user')).toHaveLength(0); // not kept: the server saved nothing
  expect(screen.getByTestId('chat-input').props.value).toBe('hello');
});

it('a daily-limit refusal takes the question back out and keeps your text', async () => {
  installFakeApi(routes({ 'POST /chat': error(429, 'chat_limit') }));
  await renderRouter(APP_DIR, { initialUrl: '/chat' });
  await fireEvent.changeText(await screen.findByTestId('chat-input'), 'one more');
  await fireEvent.press(screen.getByTestId('chat-send'));
  expect(await screen.findByTestId('form-error')).toHaveTextContent(/limit of 50 questions/);
  expect(screen.queryAllByTestId('bubble-user')).toHaveLength(0);
  expect(screen.getByTestId('chat-input').props.value).toBe('one more');
});
