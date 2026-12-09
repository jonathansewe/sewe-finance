/** The chat stream: events split across network chunks still arrive whole. */

import { API_URL, type ChatEvent, streamChat } from '@/lib/api';
import { parseSse } from '@/lib/sse';

import { forgetSession, rememberSession } from './fakeApi';

it('parseSse returns whole events and keeps the unfinished tail', () => {
  const first = parseSse<{ n: number }>('data: {"n":1}\n\ndata: {"n":2}\n\ndata: {"n":');
  expect(first.events).toEqual([{ n: 1 }, { n: 2 }]);
  const second = parseSse<{ n: number }>(`${first.rest}3}\n\n`);
  expect(second.events).toEqual([{ n: 3 }]);
  expect(second.rest).toBe('');
});

it('parseSse skips malformed lines instead of failing the whole turn', () => {
  expect(parseSse('data: not json\n\ndata: {"ok":true}\n\n').events).toEqual([{ ok: true }]);
  expect(parseSse(': a comment\n\n').events).toEqual([]);
});

it('streamChat reads a body in small chunks and passes each event on', async () => {
  await forgetSession();
  await rememberSession();
  const text =
    'data: {"type":"tool","name":"get_trend"}\n\ndata: {"type":"answer","text":"Hi €"}\n\ndata: {"type":"done"}\n\n';
  const bytes = new TextEncoder().encode(text);
  // 7-byte chunks: events (and the multi-byte "€") are cut in the middle.
  const chunks = Array.from({ length: Math.ceil(bytes.length / 7) }, (_, i) =>
    bytes.slice(i * 7, i * 7 + 7),
  );
  global.fetch = jest.fn(async (url: string | URL | Request) => {
    if (String(url).endsWith('/auth/refresh')) {
      return {
        ok: true,
        status: 200,
        json: async () => ({
          mfa_required: false,
          access_token: 'a',
          token_type: 'bearer',
          expires_in: 900,
          refresh_token: 'sid.r',
        }),
      } as Response;
    }
    expect(String(url)).toBe(`${API_URL}/chat`);
    return {
      ok: true,
      status: 200,
      body: {
        getReader: () => ({
          read: async () =>
            chunks.length
              ? { done: false, value: chunks.shift() }
              : { done: true, value: undefined },
        }),
      },
    } as unknown as Response;
  }) as typeof fetch;
  const seen: ChatEvent[] = [];
  await streamChat('hello', (e) => seen.push(e));
  expect(seen).toEqual([
    { type: 'tool', name: 'get_trend' },
    { type: 'answer', text: 'Hi €' },
    { type: 'done' },
  ]);
});
