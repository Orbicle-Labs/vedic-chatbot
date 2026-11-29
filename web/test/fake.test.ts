import assert from 'node:assert/strict';
import type { AddressInfo } from 'node:net';
import { after, before, test } from 'node:test';

import { DEFAULT_STREAM, chooseStream, createFakeServer, parseAsk } from '../fake/replay.ts';
import { foldEvents } from '../src/stream/answer.ts';
import { ask } from '../src/stream/ask.ts';
import type { StreamEvent } from '../src/stream/events.ts';
import { KEY_NETWORK } from '../src/stream/events.ts';
import { STREAMS, recordedStream } from './recorded.ts';

const server = createFakeServer({ streams: STREAMS, delayScale: 0 });
let base = '';

before(async () => {
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
  base = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
});

after(async () => {
  await new Promise<void>((resolve) => server.close(() => resolve()));
});

async function askFake(question: string, sessionId: string | null = null) {
  const events: StreamEvent[] = [];
  const sessions: string[] = [];
  await ask(
    { question, sessionId },
    { onEvent: (event) => events.push(event), onSession: (id) => sessions.push(id) },
    { base },
  );
  return { events, sessions };
}

function withoutRequestId(events: StreamEvent[]): unknown[] {
  return events.map((event) => {
    const data = { ...(event.data as unknown as Record<string, unknown>) };
    delete data.request_id;
    return { event: event.event, data };
  });
}

test('the fake replays the recorded answer exactly, through the page own reader', async () => {
  const { events, sessions } = await askFake('When is the invented lamp lit?');
  assert.deepEqual(withoutRequestId(events), withoutRequestId(recordedStream(DEFAULT_STREAM)));
  assert.equal(sessions.length, 1);
  const view = foldEvents(events);
  assert.equal(view.decision, 'answered');
  assert.equal(view.sentences.length, 2);
});

test('each question gets its own request ID, and done carries it', async () => {
  const first = foldEvents((await askFake('first invented question')).events);
  const second = foldEvents((await askFake('second invented question')).events);
  assert.ok(first.requestId && second.requestId);
  assert.notEqual(first.requestId, second.requestId);
  assert.notEqual(first.requestId, 'req-invented-0001');
});

test('a follow-up keeps the session ID it sends', async () => {
  const { sessions } = await askFake('an invented follow-up', 'session-made-1');
  assert.deepEqual(sessions, ['session-made-1']);
});

test('a question that names a stream replays that stream', async () => {
  for (const name of STREAMS.keys()) {
    const { events } = await askFake(`please show ${name} for an invented lamp`);
    assert.deepEqual(withoutRequestId(events), withoutRequestId(recordedStream(name)), name);
  }
});

test('busy and paused give the API refusals as one error event with their key', async () => {
  const busy = foldEvents((await askFake('busy invented question')).events);
  assert.equal(busy.phase, 'error');
  assert.equal(busy.messageKey, 'limits.address_minute');
  const paused = foldEvents((await askFake('paused invented question')).events);
  assert.equal(paused.messageKey, 'mode.off');
});

test('a server that cannot be reached gives the network error, not a crash', async () => {
  const events: StreamEvent[] = [];
  await ask({ question: 'invented', sessionId: null }, { onEvent: (e) => events.push(e) }, { base: 'http://127.0.0.1:9' });
  assert.equal(foldEvents(events).messageKey, KEY_NETWORK);
});

test('a stream that stops before done is treated as an error', async () => {
  const cut = 'event: sentence\ndata: {"sentence":{"text":"Half.","citations":[],"checks":{"id_ok":true,"span_ok":true,"support":"supported"}},"works":[]}\n\n';
  const fetchFn: typeof fetch = async () =>
    new Response(cut, { status: 200, headers: { 'Content-Type': 'text/event-stream' } });
  const events: StreamEvent[] = [];
  await ask({ question: 'invented', sessionId: null }, { onEvent: (e) => events.push(e) }, { fetchFn });
  const view = foldEvents(events);
  assert.equal(view.phase, 'error');
  assert.equal(view.sentences.length, 0);
});

test('the fake reads a request as the API does', () => {
  assert.deepEqual(parseAsk('{"question":"An invented question"}'), {
    question: 'An invented question',
    sessionId: null,
  });
  assert.equal(parseAsk('{"question":"   "}'), null);
  assert.equal(parseAsk(`{"question":"${'a'.repeat(1001)}"}`), null);
  assert.equal(parseAsk('{"question":"ok","extra":1}'), null);
  assert.equal(parseAsk('{"question":"ok","session_id":"bad id!"}'), null);
  assert.equal(parseAsk('not json'), null);
});

test('a stream is chosen by a whole word, never by part of one', () => {
  const names = ['answer', 'error', 'error_after_sentences', 'clarify'];
  assert.equal(chooseStream('show error_after_sentences', names), 'error_after_sentences');
  assert.equal(chooseStream('show error please', names), 'error');
  assert.equal(chooseStream('errors are invented', names), 'answer');
});

test('the fake answers 422 to an empty question, as the API does', async () => {
  const response = await fetch(`${base}/v1/ask`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: '{"question":""}',
  });
  assert.equal(response.status, 422);
});
