/**
 * Typed client for the SEWE API. Every screen calls the API through here.
 *
 * - Adds `Authorization: Bearer <access token>` to signed-in calls.
 * - On a 401, refreshes the session once and retries. Parallel requests
 *   share ONE refresh (a single promise), so they don't race each other.
 * - Turns every error into `ApiError` with the API's stable `code`, which
 *   screens translate with t(`errors.${code}`).
 * - Sends cookies (`credentials: 'include'`) only to /auth/*: a browser
 *   ignores a Set-Cookie on a cross-origin response unless the request
 *   asked for credentials, and the cookie itself is scoped to
 *   /api/v1/auth/refresh, so it is never sent anywhere else.
 */

import { parseSse } from './sse';
import {
  clearTokens,
  getAccessToken,
  getRefreshToken,
  setAccessToken,
  setRefreshToken,
  usesRefreshCookie,
} from './tokens';

function reportQuery(p: ReportParams): string {
  const query = new URLSearchParams({ period: p.period, on: p.on });
  if (p.category) query.set('category', p.category);
  if (p.currency && p.currency !== 'USD') query.set('currency', p.currency);
  return query.toString();
}

export const API_URL = process.env.EXPO_PUBLIC_API_URL ?? 'http://localhost:8000/api/v1';

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    // Optional extras, e.g. { row: 12 } for an unreadable statement line.
    public details: Record<string, string | number> = {},
  ) {
    super(message);
  }
}

// --- Response types (mirror api/app/schemas) ---------------------------------

export type TokenResponse = {
  mfa_required: false;
  access_token: string;
  token_type: 'bearer';
  expires_in: number;
  refresh_token: string | null;
};
export type MfaRequired = { mfa_required: true; mfa_token: string; methods: ('totp' | 'recovery')[] };
export type Me = {
  email: string;
  display_name: string | null;
  totp_enabled: boolean;
  passkey_count: number;
};
export type Settings = { theme: 'dark' | 'light' | 'system'; language: 'en' | 'fr' | 'es' };
export type TotpSetup = { secret: string; otpauth_uri: string; qr_svg: string };
export type PasskeyOptions = { challenge_id: string; options: Record<string, unknown> };

// Money is always an integer in the currency's smallest unit ("minor units"):
// cents for USD and EUR, whole francs for XOF. Negative = money out (M12).
export type Currency = 'USD' | 'EUR' | 'XOF';
export const CURRENCIES: readonly Currency[] = ['USD', 'EUR', 'XOF'];
export type AccountType = 'checking' | 'savings' | 'credit' | 'cash';
export type Account = {
  id: string;
  nickname: string;
  institution_name: string | null;
  type: AccountType;
  last4: string | null;
  import_format: 'csv' | 'ofx' | null;
  currency: Currency;
  current_balance_cents: number;
  balance_source: 'statement' | 'transactions';
  balance_as_of: string | null;
  transaction_count: number;
};
export type PreviewRow = {
  posted_on: string;
  description: string;
  amount_cents: number;
  is_duplicate: boolean;
  category_id: string | null;
};
export type PreviewReady = {
  status: 'ready';
  import_id: string;
  file_type: 'csv' | 'ofx' | 'qfx';
  row_count: number;
  new_count: number;
  duplicate_count: number;
  already_imported_on: string | null;
  detected_last4: string | null;
  rows: PreviewRow[];
};
export type CsvMapping = {
  date_column: number;
  description_column: number;
  date_format: string;
  amount_column: number | null;
  debit_column: number | null;
  credit_column: number | null;
  balance_column: number | null;
  negate: boolean;
};
export type MappingRequired = {
  status: 'mapping_required';
  columns: string[];
  sample: string[][];
  suggested: CsvMapping | null;
  date_formats: string[];
};
export type ImportResult = {
  import_id: string;
  imported: number;
  skipped_duplicates: number;
  account: Account;
};
export type Transaction = {
  id: string;
  account_id: string;
  posted_on: string;
  description: string;
  amount_cents: number;
  currency: Currency;
  is_cash: boolean;
  category_id: string | null; // null = Uncategorized
  category_source: 'rule' | 'ai' | 'user' | null;
};
export type Category = {
  id: string;
  builtin: boolean;
  key: string | null; // built-ins: translated with t(`categories.${key}`)
  name: string | null; // custom: the user's own text
  kind: 'expense' | 'income' | 'transfer';
  color: string;
};
export type RuleSuggestion = { match_type: 'contains'; pattern: string; matching_count: number };
export type TransactionPage = { items: Transaction[]; page: number; has_more: boolean };
// --- Reports (M5) ---
export type ReportPeriod = 'day' | 'week' | 'month' | 'year';
export type ReportParams = {
  period: ReportPeriod;
  on: string;
  category?: string;
  currency?: Currency;
};
export type Summary = {
  start: string;
  end: string;
  currency: Currency;
  spent_cents: number;
  income_cents: number;
  net_cents: number;
  transaction_count: number;
};
export type ByCategory = {
  start: string;
  end: string;
  currency: Currency;
  total_spent_cents: number;
  items: { category_id: string | null; spent_cents: number; count: number }[];
};
export type TrendPoint = { start: string; end: string; spent_cents: number; income_cents: number };
export type MerchantTotal = { merchant: string; spent_cents: number; count: number };
export type Subscription = {
  merchant: string;
  description: string;
  typical_amount_cents: number;
  cadence_days: number;
  last_seen_on: string;
  next_expected_on: string;
  count: number;
};

// --- Receipts (M6) ---
export type PaymentMethod = 'cash' | 'card' | 'other';
export type Receipt = {
  id: string;
  status: 'draft' | 'confirmed';
  merchant: string | null;
  total_cents: number | null; // positive: what was paid
  purchased_on: string | null;
  payment_method: PaymentMethod | null;
  line_items: Record<string, string>[];
  read_by_ai: boolean; // false: nothing could be read; fill the fields in by hand
  candidates: Transaction[]; // card rows it could be, best first
};
export type ReceiptPatch = Partial<
  Pick<Receipt, 'merchant' | 'total_cents' | 'purchased_on' | 'payment_method'>
>;
export type ReceiptConfirm = {
  mode: 'cash' | 'match' | 'keep';
  transaction_id?: string;
  category_id?: string | null;
};

// --- Settings (M8) ---
export type SessionInfo = {
  id: string;
  device: string;
  created_at: string;
  last_seen_at: string;
  current: boolean;
};
export type PasskeyInfo = { id: string; label: string; created_at: string; last_used_at: string | null };

// --- Chat (M7) ---
export type ChatMessage = {
  id: string;
  role: 'user' | 'assistant';
  content: string; // empty for an "unverified" assistant turn
  status: 'ok' | 'unverified';
  created_at: string;
};
export type ChatEvent =
  | { type: 'tool'; name: string }
  | { type: 'answer'; text: string }
  | { type: 'unverified' }
  | { type: 'error'; code: string }
  | { type: 'done' };

/** A picked file: a web File/Blob, or a native file URI. */
export type UploadFile = { name: string; blob?: Blob; uri?: string; type?: string };

/** Add a picked file to a multipart body, the way each platform wants it. */
function appendFile(form: FormData, field: string, file: UploadFile): void {
  if (file.blob) {
    form.append(field, file.blob, file.name);
  } else {
    // React Native's FormData takes { uri, name, type } for a local file.
    form.append(field, { uri: file.uri, name: file.name, type: file.type } as unknown as Blob);
  }
}

// --- Core request ------------------------------------------------------------

type Method = 'GET' | 'POST' | 'PATCH' | 'DELETE';
type RequestOptions = { method?: Method; body?: unknown; form?: FormData; auth?: boolean };

let sessionEndedHandler: () => void = () => {};

/** AuthProvider registers this so a failed refresh signs the app out. */
export function onSessionEnded(handler: () => void): void {
  sessionEndedHandler = handler;
}

async function send(path: string, options: RequestOptions, withAuth: boolean): Promise<Response> {
  const headers: Record<string, string> = {};
  // For FormData the browser sets Content-Type itself (with the boundary).
  if (options.body !== undefined) headers['Content-Type'] = 'application/json';
  const access = getAccessToken();
  if (withAuth && access) headers.Authorization = `Bearer ${access}`;
  try {
    return await fetch(`${API_URL}${path}`, {
      method: options.method ?? 'GET',
      headers,
      body: options.form ?? (options.body === undefined ? undefined : JSON.stringify(options.body)),
      credentials: path.startsWith('/auth/') ? 'include' : 'omit',
    });
  } catch {
    throw new ApiError(0, 'network_error', 'Could not reach the server');
  }
}

async function parse<T>(response: Response): Promise<T> {
  if (response.status === 204) return undefined as T;
  const data: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const error = (
      data as {
        error?: { code?: string; message?: string; details?: Record<string, string | number> };
      } | null
    )?.error;
    throw new ApiError(
      response.status,
      error?.code ?? 'unknown',
      error?.message ?? '',
      error?.details ?? {},
    );
  }
  return data as T;
}

/** A file download (report export): same auth and refresh, returns a Blob. */
export async function download(path: string): Promise<Blob> {
  let response = await send(path, {}, true);
  if (response.status === 401 && (await refreshSession())) response = await send(path, {}, true);
  if (!response.ok) await parse<never>(response); // throws the API's ApiError
  return response.blob();
}

/**
 * POST a question and call `onEvent` for each server-sent event as it arrives.
 * Where the platform can't stream a response body, the whole stream is read at
 * the end instead; the events are the same, only later.
 */
export async function streamChat(
  message: string,
  onEvent: (event: ChatEvent) => void,
): Promise<void> {
  const options: RequestOptions = { method: 'POST', body: { message } };
  let response = await send('/chat', options, true);
  if (response.status === 401 && (await refreshSession())) {
    response = await send('/chat', options, true);
  }
  if (!response.ok) await parse<never>(response); // throws the API's ApiError (e.g. chat_limit)
  let buffer = '';
  const reader = response.body?.getReader?.();
  if (reader) {
    const decoder = new TextDecoder();
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const parsed = parseSse<ChatEvent>(buffer);
      buffer = parsed.rest;
      parsed.events.forEach(onEvent);
    }
  } else {
    buffer = await response.text();
  }
  parseSse<ChatEvent>(`${buffer}\n\n`).events.forEach(onEvent);
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const withAuth = options.auth ?? true;
  let response = await send(path, options, withAuth);
  if (response.status === 401 && withAuth && (await refreshSession())) {
    response = await send(path, options, withAuth);
  }
  return parse<T>(response);
}

// --- Refresh (one at a time) -------------------------------------------------

let refreshing: Promise<boolean> | null = null;

/** Get a new access token. Concurrent callers share the same attempt. */
export function refreshSession(): Promise<boolean> {
  if (!refreshing) {
    refreshing = doRefresh().finally(() => {
      refreshing = null;
    });
  }
  return refreshing;
}

async function doRefresh(): Promise<boolean> {
  let body: { refresh_token: string } | undefined;
  if (!usesRefreshCookie) {
    const stored = await getRefreshToken();
    if (!stored) return false;
    body = { refresh_token: stored };
  }
  try {
    const response = await send('/auth/refresh', { method: 'POST', body }, false);
    if (!response.ok) {
      await clearTokens();
      sessionEndedHandler();
      return false;
    }
    await storeTokens((await response.json()) as TokenResponse);
    return true;
  } catch {
    return false; // offline: keep the stored token and try again later
  }
}

export async function storeTokens(tokens: TokenResponse): Promise<void> {
  setAccessToken(tokens.access_token);
  if (tokens.refresh_token) await setRefreshToken(tokens.refresh_token);
}

// --- Endpoints ---------------------------------------------------------------

const post = <T>(path: string, body?: unknown, auth = false) =>
  request<T>(path, { method: 'POST', body, auth });

export const api = {
  signup: (email: string, password: string, language: string) =>
    post<{ status: 'verification_sent' }>('/auth/signup', { email, password, language }),
  verifyEmail: (email: string, code: string) =>
    post<TokenResponse>('/auth/verify-email', { email, code }),
  login: (email: string, password: string) =>
    post<TokenResponse | MfaRequired>('/auth/login', { email, password }),
  totpLogin: (mfaToken: string, code: string) =>
    post<TokenResponse>('/auth/totp/verify', { mfa_token: mfaToken, code }),
  recoveryLogin: (mfaToken: string, code: string) =>
    post<TokenResponse>('/auth/recovery/verify', { mfa_token: mfaToken, code }),
  totpSetup: () => post<TotpSetup>('/auth/totp/setup', undefined, true),
  totpConfirm: (code: string) =>
    post<{ recovery_codes: string[] }>('/auth/totp/verify', { code }, true),
  logout: () => post<void>('/auth/logout', undefined, true),
  me: () => request<Me>('/me'),
  getSettings: () => request<Settings>('/settings'),
  patchSettings: (patch: Partial<Settings>) =>
    request<Settings>('/settings', { method: 'PATCH', body: patch }),
  passkeyRegisterOptions: () =>
    post<PasskeyOptions>('/auth/passkey/register/options', undefined, true),
  passkeyRegisterVerify: (challengeId: string, credential: unknown, label: string) =>
    post<{ id: string; label: string }>(
      '/auth/passkey/register/verify',
      { challenge_id: challengeId, credential, label },
      true,
    ),
  passkeyLoginOptions: () => post<PasskeyOptions>('/auth/passkey/login/options'),
  passkeyLoginVerify: (challengeId: string, credential: unknown) =>
    post<TokenResponse>('/auth/passkey/login/verify', { challenge_id: challengeId, credential }),

  // --- Bank data (M3) ---
  accounts: () => request<Account[]>('/accounts'),
  createAccount: (nickname: string, type: AccountType, currency: Currency = 'USD') =>
    request<Account>('/accounts', { method: 'POST', body: { nickname, type, currency } }),
  transactions: (params: { page?: number; account?: string; category?: string } = {}) => {
    const query = new URLSearchParams({ page: String(params.page ?? 1) });
    if (params.account) query.set('account', params.account);
    if (params.category) query.set('category', params.category);
    return request<TransactionPage>(`/transactions?${query.toString()}`);
  },
  previewImport: (file: UploadFile, accountId: string, mapping?: CsvMapping) => {
    const form = new FormData();
    appendFile(form, 'file', file);
    form.append('account_id', accountId);
    if (mapping) form.append('mapping', JSON.stringify(mapping));
    return request<PreviewReady | MappingRequired>('/imports/preview', { method: 'POST', form });
  },
  confirmImport: (importId: string) =>
    request<ImportResult>(`/imports/${importId}/confirm`, { method: 'POST' }),

  // --- Categories (M4) ---
  categories: () => request<Category[]>('/categories'),
  createCategory: (name: string, kind: Category['kind'] = 'expense') =>
    request<Category>('/categories', { method: 'POST', body: { name, kind } }),
  setCategory: (transactionId: string, categoryId: string | null) =>
    request<{ transaction: Transaction; rule_suggestion: RuleSuggestion | null }>(
      `/transactions/${transactionId}`,
      { method: 'PATCH', body: { category_id: categoryId } },
    ),
  bulkCategorize: (transactionIds: string[], categoryId: string | null) =>
    request<{ updated: number }>('/transactions/bulk-categorize', {
      method: 'POST',
      body: { transaction_ids: transactionIds, category_id: categoryId },
    }),
  reportSummary: (p: ReportParams) => request<Summary>(`/reports/summary?${reportQuery(p)}`),
  reportByCategory: (p: ReportParams) =>
    request<ByCategory>(`/reports/by-category?${reportQuery(p)}`),
  reportTrend: (p: ReportParams) =>
    request<{ items: TrendPoint[] }>(`/reports/trend?${reportQuery(p)}&count=6`),
  reportTopMerchants: (p: ReportParams) =>
    request<{ items: MerchantTotal[] }>(`/reports/top-merchants?${reportQuery(p)}`),
  subscriptions: (currency: Currency = 'USD') =>
    request<Subscription[]>(
      `/reports/subscriptions${currency === 'USD' ? '' : `?currency=${currency}`}`,
    ),
  reportCurrencies: () => request<{ items: Currency[] }>('/reports/currencies'),
  exportReport: (format: 'csv' | 'pdf', p: ReportParams) =>
    download(`/reports/export?format=${format}&${reportQuery(p)}`),
  createRule: (pattern: string, categoryId: string) =>
    request<{ recategorized: number }>('/category-rules', {
      method: 'POST',
      body: { match_type: 'contains', pattern, category_id: categoryId },
    }),

  // --- Receipts (M6) ---
  scanReceipt: (photo: UploadFile) => {
    const form = new FormData();
    appendFile(form, 'image', photo);
    return request<Receipt>('/receipts/scan', { method: 'POST', form });
  },
  patchReceipt: (id: string, patch: ReceiptPatch) =>
    request<Receipt>(`/receipts/${id}`, { method: 'PATCH', body: patch }),
  confirmReceipt: (id: string, body: ReceiptConfirm) =>
    request<{ receipt: Receipt; transaction: Transaction | null }>(`/receipts/${id}/confirm`, {
      method: 'POST',
      body,
    }),

  // --- Chat (M7) ---
  chatHistory: () => request<{ items: ChatMessage[] }>('/chat/history'),
  clearChat: () => request<void>('/chat/history', { method: 'DELETE' }),

  // --- Settings (M8) ---
  sessions: () => request<SessionInfo[]>('/sessions'),
  revokeSession: (id: string) => request<void>(`/sessions/${id}`, { method: 'DELETE' }),
  passkeys: () => request<PasskeyInfo[]>('/auth/passkey'),
  removePasskey: (id: string) => request<void>(`/auth/passkey/${id}`, { method: 'DELETE' }),
  regenerateRecoveryCodes: (totpCode: string) =>
    post<{ recovery_codes: string[] }>('/auth/recovery/regenerate', { totp_code: totpCode }, true),
  exportEverything: () => download('/settings/export'),
  deleteAccount: (password: string) =>
    request<void>('/me', { method: 'DELETE', body: { password } }),
};
