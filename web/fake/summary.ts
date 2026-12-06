// A hand-made summary (X8.2, D-78), in the shape of C's 0dd326b and D's f0179f4: a stage `summary`
// with start and done, then one `summary` event `{request_id, sentences: [{text, rests_on}]}`,
// just before `done`, which carries the language. The fake API adds it to a recorded stream, so
// the page shows a summary before the server's is recorded. Invented text only.

import type { RecordedEvent } from './replay.ts';

export const SUMMARY_TEXTS: readonly string[] = [
  'In short, both invented teachers tie the morning flame to the waking of the water.',
  'One speaks of the lighting and the other of how long it lasts, so their two readings sit side by side.',
];

/** The stream with a summary stage and a summary before its `done`. The summary's sentences rest
 *  on the stream's statements, numbered from 1 in the order their `sentence` events came. */
export function withSummary(events: readonly RecordedEvent[], texts: readonly string[] = SUMMARY_TEXTS): RecordedEvent[] {
  const done = events.findIndex((event) => event.event === 'done');
  const statements = events.filter((event) => event.event === 'sentence').length;
  if (done === -1 || statements === 0) {
    return [...events];
  }
  const requestId = String(events[done]?.data.request_id ?? '');
  const stage = (status: 'start' | 'done', elapsed: number | null): RecordedEvent => ({
    event: 'stage',
    data: {
      request_id: requestId,
      stage: 'summary',
      status,
      message_key: 'stage.summary',
      elapsed_ms: elapsed,
      count: null,
    },
  });
  const all = Array.from({ length: statements }, (_, i) => i + 1);
  const summary: RecordedEvent = {
    event: 'summary',
    data: {
      request_id: requestId,
      sentences: texts.map((text, i) => ({ text, rests_on: i === 0 ? all : all.slice(-1) })),
    },
  };
  return [...events.slice(0, done), stage('start', null), stage('done', 2100), summary, ...events.slice(done)];
}

/** The streams the fake adds by hand: `summary`, the full answer with a summary, and
 *  `deep_summary`, the deep answer with one. A question names them by the word. */
export function summaryStreams(streams: ReadonlyMap<string, RecordedEvent[]>): [string, RecordedEvent[]][] {
  const added: [string, RecordedEvent[]][] = [];
  for (const [name, base] of [
    ['summary', 'answer'],
    ['deep_summary', 'deep'],
  ] as const) {
    const events = streams.get(base);
    if (events !== undefined) {
      added.push([name, withSummary(events)]);
    }
  }
  return added;
}
