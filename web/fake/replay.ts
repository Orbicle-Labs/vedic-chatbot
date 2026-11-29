// The fake API: replays session D's recorded streams as server-sent events, as POST /v1/ask
// sends them (src/vedic/api/app.py). Node's own modules only, so it runs before `npm install`.
//
// Which stream: the question names it by a word, such as "clarify" or "not_found". Without
// one, the full answer of stream_invented.jsonl is replayed. Two words give the API's
// refusals instead of a stream: "busy" (429) and "paused" (503).

import { randomUUID } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { createServer } from 'node:http';
import type { IncomingMessage, Server, ServerResponse } from 'node:http';
import { setTimeout as sleep } from 'node:timers/promises';

export const FIXTURES = new URL('../../tests/fixtures/', import.meta.url);
export const DEFAULT_STREAM = 'answer';
export const MAX_QUESTION_CHARS = 1000; // ARCHITECTURE 11, as the API checks it
const MAX_BODY_BYTES = 16_384;
const SESSION_ID = /^[A-Za-z0-9_-]{1,64}$/;

export interface RecordedEvent {
  event: string;
  data: Record<string, unknown>;
}

export type Streams = Map<string, RecordedEvent[]>;

function jsonLines(text: string): Record<string, unknown>[] {
  return text
    .split(/\r?\n/)
    .filter((line) => line.trim() !== '')
    .map((line) => JSON.parse(line) as Record<string, unknown>);
}

function recorded(row: Record<string, unknown>): RecordedEvent {
  return { event: String(row.event), data: row.data as Record<string, unknown> };
}

/** The recorded streams by name: "answer", then each `stream` of the other file. */
export function loadStreams(dir: URL = FIXTURES): Streams {
  const streams: Streams = new Map();
  const answer = readFileSync(new URL('stream_invented.jsonl', dir), 'utf-8');
  streams.set(DEFAULT_STREAM, jsonLines(answer).map(recorded));
  const other = readFileSync(new URL('stream_invented_other.jsonl', dir), 'utf-8');
  for (const row of jsonLines(other)) {
    const name = String(row.stream);
    const events = streams.get(name) ?? [];
    events.push(recorded(row));
    streams.set(name, events);
  }
  return streams;
}

/** The stream a question names by a word, or the full answer. */
export function chooseStream(question: string, names: Iterable<string>): string {
  const words = new Set(question.toLowerCase().split(/[^a-z_]+/));
  for (const name of names) {
    if (name !== DEFAULT_STREAM && words.has(name)) {
      return name;
    }
  }
  return DEFAULT_STREAM;
}

// Pauses between events, in milliseconds, so the page shows the answer as it grows.
const PAUSE: Record<string, number> = { stage: 250, sentence: 600, part: 300 };
const OTHER_PAUSE = 150;

export interface FakeOptions {
  streams: Streams;
  delayScale?: number; // 0 in the tests
}

function sendJson(
  res: ServerResponse,
  status: number,
  body: unknown,
  headers: Record<string, string> = {},
): void {
  res.writeHead(status, { 'Content-Type': 'application/json', ...headers });
  res.end(JSON.stringify(body));
}

async function readBody(req: IncomingMessage): Promise<string | null> {
  const chunks: Buffer[] = [];
  let size = 0;
  for await (const chunk of req) {
    const buffer = chunk as Buffer;
    size += buffer.length;
    if (size > MAX_BODY_BYTES) {
      return null;
    }
    chunks.push(buffer);
  }
  return Buffer.concat(chunks).toString('utf-8');
}

interface Question {
  question: string;
  sessionId: string | null;
}

/** The request as the API's AskRequest reads it, or null where the API answers 422. */
export function parseAsk(text: string | null): Question | null {
  if (text === null) {
    return null;
  }
  let body: unknown;
  try {
    body = JSON.parse(text);
  } catch {
    return null;
  }
  if (typeof body !== 'object' || body === null || Array.isArray(body)) {
    return null;
  }
  const fields = body as Record<string, unknown>;
  if (Object.keys(fields).some((key) => key !== 'question' && key !== 'session_id')) {
    return null; // the API forbids other fields
  }
  const { question, session_id: sessionId } = fields;
  if (typeof question !== 'string' || question.trim() === '' || question.length > MAX_QUESTION_CHARS) {
    return null;
  }
  if (sessionId !== undefined && sessionId !== null) {
    if (typeof sessionId !== 'string' || !SESSION_ID.test(sessionId)) {
      return null;
    }
    return { question, sessionId };
  }
  return { question, sessionId: null };
}

function newId(): string {
  return randomUUID().replaceAll('-', '');
}

async function replay(res: ServerResponse, events: RecordedEvent[], requestId: string, scale: number): Promise<void> {
  let gone = false;
  res.on('close', () => {
    gone = true;
  });
  for (const recordedEvent of events) {
    const pause = (PAUSE[recordedEvent.event] ?? OTHER_PAUSE) * scale;
    if (pause > 0) {
      await sleep(pause);
    }
    if (gone) {
      return;
    }
    const data =
      'request_id' in recordedEvent.data ? { ...recordedEvent.data, request_id: requestId } : recordedEvent.data;
    res.write(`event: ${recordedEvent.event}\ndata: ${JSON.stringify(data)}\n\n`);
  }
  res.end();
}

async function handleAsk(req: IncomingMessage, res: ServerResponse, options: FakeOptions): Promise<void> {
  const asked = parseAsk(await readBody(req));
  if (asked === null) {
    sendJson(res, 422, { detail: 'A question is needed.' });
    return;
  }
  const words = new Set(asked.question.toLowerCase().split(/[^a-z_]+/));
  if (words.has('paused')) {
    sendJson(res, 503, { detail: 'The service is paused. Please try later.', message_key: 'mode.off' });
    return;
  }
  const sessionId = asked.sessionId ?? newId();
  if (words.has('busy')) {
    sendJson(
      res,
      429,
      { detail: 'Too many questions. Please wait.', message_key: 'limits.address_minute' },
      { 'Retry-After': '30' },
    );
    return;
  }
  const requestId = newId();
  const name = chooseStream(asked.question, options.streams.keys());
  const events = options.streams.get(name) ?? [];
  res.writeHead(200, {
    'Content-Type': 'text/event-stream; charset=utf-8',
    'Cache-Control': 'no-cache',
    'X-Request-ID': requestId,
    'X-Session-ID': sessionId,
  });
  await replay(res, events, requestId, options.delayScale ?? 1);
}

export function createFakeServer(options: FakeOptions): Server {
  return createServer((req, res) => {
    const path = (req.url ?? '/').split('?')[0];
    if (req.method === 'GET' && path === '/healthz') {
      sendJson(res, 200, { status: 'ok', version: 'fake' });
      return;
    }
    if (req.method === 'POST' && path === '/v1/ask') {
      handleAsk(req, res, options).catch(() => {
        if (!res.headersSent) {
          sendJson(res, 500, { detail: 'The fake server failed.' });
        } else {
          res.end();
        }
      });
      return;
    }
    sendJson(res, 404, { detail: 'Not found.' });
  });
}
