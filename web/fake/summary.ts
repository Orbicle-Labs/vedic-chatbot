// A hand-made summary (X8.2, D-78), in the shape of C's 0dd326b and D's f0179f4: a stage `summary`
// with start and done, then one `summary` event `{request_id, sentences: [{text, rests_on}]}`,
// just before `done`, which carries the language. The request's first stage event carries
// `summary_planned: true` (D's field, agreed 6 Dec): a summary may follow. The fake API adds these
// to a recorded stream, so the page shows a summary before the server's is recorded. Invented
// text only.

import type { RecordedEvent } from './replay.ts';

export const SUMMARY_TEXTS: readonly string[] = [
  'In short, both invented teachers tie the morning flame to the waking of the water.',
  'One speaks of the lighting and the other of how long it lasts, so their two readings sit side by side.',
];

export interface SummaryOptions {
  texts?: readonly string[]; // the summary's sentences; none: the summary is late or failed
  planned?: boolean; // the first stage event carries summary_planned (default true)
}

/** The stream with its first stage event marked `summary_planned`. */
export function withPlan(events: readonly RecordedEvent[]): RecordedEvent[] {
  const first = events.findIndex((event) => event.event === 'stage');
  return events.map((event, i) => (i === first ? { ...event, data: { ...event.data, summary_planned: true } } : event));
}

/** The stream with a summary stage and a summary before its `done`. The summary's sentences rest
 *  on the stream's statements, numbered from 1 in the order their `sentence` events came. With no
 *  texts, the summary stage runs but no summary comes, as when it is late or fails. */
export function withSummary(events: readonly RecordedEvent[], options: SummaryOptions = {}): RecordedEvent[] {
  const { texts = SUMMARY_TEXTS, planned = true } = options;
  const done = events.findIndex((event) => event.event === 'done');
  const statements = events.filter((event) => event.event === 'sentence').length;
  if (done === -1 || statements === 0) {
    return [...events];
  }
  const requestId = String(events[done]?.data.request_id ?? '');
  // The server's stage done counts the summary's sentences (request 47ebdc60…, 6 Dec).
  const stage = (status: 'start' | 'done', elapsed: number | null): RecordedEvent => ({
    event: 'stage',
    data: {
      request_id: requestId,
      stage: 'summary',
      status,
      message_key: 'stage.summary',
      elapsed_ms: elapsed,
      count: status === 'done' && texts.length > 0 ? texts.length : null,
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
  const added = texts.length > 0 ? [stage('start', null), stage('done', 2100), summary] : [stage('start', null), stage('done', 9000)];
  const stream = [...events.slice(0, done), ...added, ...events.slice(done)];
  return planned ? withPlan(stream) : stream;
}

/** The streams the fake adds by hand, named by a word in the question: `summary` and
 *  `deep_summary`, the full and the deep answer with a summary; `summary_late`, the full answer
 *  whose planned summary never comes; `summary_unplanned`, a summary with no summary_planned. */
export function summaryStreams(streams: ReadonlyMap<string, RecordedEvent[]>): [string, RecordedEvent[]][] {
  const added: [string, RecordedEvent[]][] = [];
  const recipes: [string, string, SummaryOptions][] = [
    ['summary', 'answer', {}],
    ['deep_summary', 'deep', {}],
    ['summary_late', 'answer', { texts: [] }],
    ['summary_unplanned', 'answer', { planned: false }],
  ];
  for (const [name, base, options] of recipes) {
    const events = streams.get(base);
    if (events !== undefined) {
      added.push([name, withSummary(events, options)]);
    }
  }
  return added;
}
