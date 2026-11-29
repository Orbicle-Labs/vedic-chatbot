// Send one question to POST /v1/ask and hand each event to the page as it arrives.
// Uses only fetch and web streams, so the same code runs in the browser and in Node's tests.

import type { StreamEvent } from './events.ts';
import { KEY_GENERIC, KEY_NETWORK, pageError, toStreamEvent } from './events.ts';
import { createSseParser } from './sse.ts';

export interface AskInput {
  question: string;
  sessionId: string | null; // null for the first question; the API then makes one
  detailed?: boolean; // the "detailed answer" button: ask for the deep path (proposed to C and D)
}

export interface AskOptions {
  base?: string; // '' in the page: Vite and Caddy put the API on the same address
  signal?: AbortSignal;
  fetchFn?: typeof fetch;
}

export interface AskHandlers {
  onEvent: (event: StreamEvent) => void;
  onSession?: (sessionId: string) => void;
}

/** The message key of a refusal the API sends as JSON instead of a stream. */
async function refusalKey(response: Response): Promise<string> {
  try {
    const body: unknown = await response.json();
    if (typeof body === 'object' && body !== null && 'message_key' in body) {
      const key = (body as { message_key: unknown }).message_key;
      if (typeof key === 'string' && key !== '') {
        return key;
      }
    }
  } catch {
    // not JSON: fall through to the generic key
  }
  return KEY_GENERIC;
}

/**
 * Ask one question. Every outcome reaches `onEvent`: the stream's own events, or one error
 * event that the page makes for a refusal (429, 503), a network failure or a cut stream.
 */
export async function ask(input: AskInput, handlers: AskHandlers, options: AskOptions = {}): Promise<void> {
  const fetchFn = options.fetchFn ?? fetch;
  const body: Record<string, string | boolean> = { question: input.question };
  if (input.sessionId !== null) {
    body.session_id = input.sessionId;
  }
  if (input.detailed === true) {
    body.detailed = true; // sent only when asked for, so a plain question stays as the API knows it
  }
  let response: Response;
  try {
    response = await fetchFn(`${options.base ?? ''}/v1/ask`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
      body: JSON.stringify(body),
      signal: options.signal,
    });
  } catch {
    if (options.signal?.aborted) {
      return;
    }
    handlers.onEvent(pageError(KEY_NETWORK));
    return;
  }
  const requestId = response.headers.get('X-Request-ID') ?? '';
  const sessionId = response.headers.get('X-Session-ID');
  if (sessionId !== null && handlers.onSession) {
    handlers.onSession(sessionId);
  }
  if (!response.ok || response.body === null) {
    handlers.onEvent(pageError(await refusalKey(response), requestId));
    return;
  }

  const parser = createSseParser();
  const decoder = new TextDecoder('utf-8');
  const reader = response.body.getReader();
  let ended = false;
  const deliver = (text: string): void => {
    for (const message of parser.push(text)) {
      const event = toStreamEvent(message.event, message.data);
      if (event === null || ended) {
        continue;
      }
      if (event.event === 'done' || event.event === 'error') {
        ended = true;
      }
      handlers.onEvent(event);
    }
  };
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) {
        break;
      }
      deliver(decoder.decode(value, { stream: true }));
    }
    deliver(decoder.decode());
  } catch {
    if (options.signal?.aborted) {
      return;
    }
  }
  if (!ended) {
    // the stream stopped before done or error: what was shown cannot be trusted as whole
    handlers.onEvent(pageError(KEY_NETWORK, requestId));
  }
}
