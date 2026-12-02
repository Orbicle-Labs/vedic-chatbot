// The admin screens' calls. The token goes only in the Authorization header, never in a URL
// (#101). Every failure comes back as a message key, as the chat page's do.

import { KEY_GENERIC, KEY_NETWORK } from '../stream/events.ts';
import type { ItemDetail, ItemKind, ItemList, Numbers } from './types.ts';

// `reason`: the code a refusal names, such as why an answer cannot be approved (admin.unservable,
// audit 2.1). Only a code of letters and underscores is kept, so no free text reaches the screen.
export type Result<T> = { ok: true; data: T } | { ok: false; key: string; status: number; reason?: string };

export interface CallOptions {
  base?: string;
  fetchFn?: typeof fetch;
}

const KEY_BY_STATUS: Record<number, string> = {
  401: 'admin.unauthorized',
  404: 'admin.not_found',
  409: 'admin.wrong_status',
  422: 'admin.bad_request',
  429: 'admin.too_many', // 10 wrong tokens from one address in 10 minutes (D's guard, #101)
  503: 'admin.store_down',
};

async function call<T>(
  path: string,
  token: string,
  init: { method: 'GET' | 'POST'; body?: unknown },
  options: CallOptions,
): Promise<Result<T>> {
  const fetchFn = options.fetchFn ?? fetch;
  let response: Response;
  try {
    response = await fetchFn(`${options.base ?? ''}${path}`, {
      method: init.method,
      headers: {
        Authorization: `Bearer ${token}`,
        ...(init.body === undefined ? {} : { 'Content-Type': 'application/json' }),
      },
      body: init.body === undefined ? undefined : JSON.stringify(init.body),
    });
  } catch {
    return { ok: false, key: KEY_NETWORK, status: 0 };
  }
  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    body = null;
  }
  if (response.ok) {
    return { ok: true, data: body as T };
  }
  const fields = typeof body === 'object' && body !== null ? (body as Record<string, unknown>) : {};
  const sent = fields['message_key'];
  const key = typeof sent === 'string' && sent !== '' ? sent : (KEY_BY_STATUS[response.status] ?? KEY_GENERIC);
  const reason = fields['reason'];
  return typeof reason === 'string' && /^[a-z_]{1,64}$/.test(reason)
    ? { ok: false, key, status: response.status, reason }
    : { ok: false, key, status: response.status };
}

export function listItems(
  token: string,
  kind: ItemKind,
  cursor: string | null,
  options: CallOptions = {},
): Promise<Result<ItemList>> {
  const query = new URLSearchParams({ kind, limit: '50' });
  if (cursor !== null) {
    query.set('cursor', cursor);
  }
  return call<ItemList>(`/v1/review/items?${query.toString()}`, token, { method: 'GET' }, options);
}

export function getItem(token: string, id: string, options: CallOptions = {}): Promise<Result<ItemDetail>> {
  return call<ItemDetail>(`/v1/review/items/${encodeURIComponent(id)}`, token, { method: 'GET' }, options);
}

export function approveItem(
  token: string,
  id: string,
  note: string,
  options: CallOptions = {},
): Promise<Result<ItemDetail>> {
  const body = note.trim() === '' ? {} : { note: note.trim() };
  return call<ItemDetail>(`/v1/review/items/${encodeURIComponent(id)}/approve`, token, { method: 'POST', body }, options);
}

export function retireItem(
  token: string,
  id: string,
  reason: string,
  options: CallOptions = {},
): Promise<Result<ItemDetail>> {
  return call<ItemDetail>(
    `/v1/review/items/${encodeURIComponent(id)}/retire`,
    token,
    { method: 'POST', body: { reason: reason.trim() } },
    options,
  );
}

export function getNumbers(token: string, days: number, options: CallOptions = {}): Promise<Result<Numbers>> {
  return call<Numbers>(`/v1/ops/numbers?days=${days}`, token, { method: 'GET' }, options);
}
