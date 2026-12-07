// X8.2 and X8.4: the summary of an answer, under its statements, as the page folds it from the
// stream. Node alone.

import assert from 'node:assert/strict';
import { test } from 'node:test';

import { SUMMARY_TEXTS, summaryStreams, withSummary } from '../fake/summary.ts';
import type { RecordedEvent } from '../fake/replay.ts';
import {
  EMPTY_VIEW,
  answerReady,
  currentStage,
  foldEvent,
  foldEvents,
  shownSummary,
  summaryStarted,
  waitsForSummary,
} from '../src/stream/answer.ts';
import { toStreamEvent } from '../src/stream/events.ts';
import type { StreamEvent } from '../src/stream/events.ts';
import { hasText, stageText, t } from '../src/strings.ts';
import { STREAMS, recordedStream } from './recorded.ts';

function events(recorded: readonly RecordedEvent[]): StreamEvent[] {
  return recorded.map((event) => {
    const parsed = toStreamEvent(event.event, JSON.stringify(event.data));
    assert.ok(parsed !== null, event.event);
    return parsed;
  });
}

const ANSWER = STREAMS.get('answer') ?? [];
const WITH_SUMMARY = events(withSummary(ANSWER));

test('the hand-made stream puts the summary after the last sentence and just before done', () => {
  const kinds = WITH_SUMMARY.map((event) => event.event);
  const summary = kinds.indexOf('summary');
  assert.ok(summary > kinds.lastIndexOf('sentence'));
  assert.equal(kinds[summary + 1], 'done', 'C plans it at the end, just before done');
  assert.equal(kinds.filter((kind) => kind === 'summary').length, 1);
});

test('the summary is folded beside the statements, which do not change', () => {
  const plain = foldEvents(recordedStream('answer'));
  const view = foldEvents(WITH_SUMMARY);
  assert.deepEqual(view.sentences, plain.sentences);
  assert.deepEqual(view.references, plain.references);
  assert.equal(view.decision, 'answered');
  const summary = shownSummary(view);
  assert.ok(summary !== null);
  assert.deepEqual(
    summary.sentences.map((s) => s.text),
    [...SUMMARY_TEXTS],
  );
  assert.deepEqual(summary.sentences[0]?.rests_on, [1, 2], 'positions of the statements, from 1');
  assert.equal(shownSummary(plain), null, 'no summary event, no summary');
});

test('each stream of the fake that has statements gets a summary; the others stay as recorded', () => {
  const added = new Map(summaryStreams(STREAMS));
  assert.deepEqual([...added.keys()], ['summary', 'deep_summary', 'summary_late', 'summary_unplanned']);
  for (const name of ['summary', 'deep_summary', 'summary_unplanned']) {
    assert.ok(shownSummary(foldEvents(events(added.get(name) ?? []))) !== null, name);
  }
  assert.equal(shownSummary(foldEvents(events(added.get('summary_late') ?? []))), null, 'late: no summary came');
  const notFound = STREAMS.get('not_found') ?? [];
  assert.deepEqual(withSummary(notFound), notFound, 'a reply with no statements gets no summary');
});

test('a summary stands only above statements: not above a list, passages, or nothing', () => {
  const view = foldEvents(WITH_SUMMARY);
  assert.equal(shownSummary({ ...view, sentences: [] }), null);
  assert.equal(shownSummary({ ...view, list: { kind: 'deity', total: 1, rows: [], complete: true } }), null);
  const passage = { passage_id: 'p', mantra_id: 'm', work_id: 'w', text: 'Invented.', reference: { mantra_id: 'm', work_id: 'w', display: 'Invented' } };
  assert.equal(shownSummary({ ...view, passages: [passage] }), null);
});

test('a malformed summary is left out, never drawn half', () => {
  const base = foldEvents(recordedStream('answer').slice(0, -1)); // before done
  const odd = [
    { request_id: 'r', language: 'en', sentences: [] },
    { request_id: 'r', language: 'en', sentences: 'not a list' },
    { request_id: 'r', language: 'en', sentences: [{ text: '   ', rests_on: [1] }] },
    { request_id: 'r', language: 'en' },
  ];
  for (const data of odd) {
    const event = toStreamEvent('summary', JSON.stringify(data));
    assert.ok(event !== null);
    assert.equal(foldEvent(base, event).summary, null, JSON.stringify(data));
  }
  const loose = toStreamEvent(
    'summary',
    JSON.stringify({ request_id: 'r', language: 'en', sentences: [{ text: 'An invented line.', rests_on: [1, 'two', 2.5] }, { text: 7 }] }),
  );
  assert.ok(loose !== null);
  assert.deepEqual(foldEvent(base, loose).summary?.sentences, [{ text: 'An invented line.', rests_on: [1] }]);
});

test('an error after the summary clears it with everything else', () => {
  const view = foldEvents([
    ...WITH_SUMMARY.filter((event) => event.event !== 'done'),
    { event: 'error', data: { request_id: 'r', fixed_text: null, message_key: 'error.generic' } },
  ]);
  assert.equal(view.phase, 'error');
  assert.equal(view.summary, null);
});

test('the summary stage is the live line while the summary is written, in both languages', () => {
  const index = WITH_SUMMARY.findIndex((event) => event.event === 'summary');
  const view = foldEvents(WITH_SUMMARY.slice(0, index - 1)); // the summary stage has started
  const stage = currentStage(view);
  assert.ok(stage !== null);
  assert.equal(stageText(stage), 'Summing up the answer');
  assert.equal(stageText(stage, 'hi'), 'उत्तर का सार लिखा जा रहा है');
  assert.equal(currentStage(EMPTY_VIEW), null);
});

test('the summary and its wait say the statements stand above them, in both languages (X8.4)', () => {
  assert.equal(t('ui.summary'), 'Summary');
  assert.equal(t('ui.summary', {}, 'hi'), 'सार');
  for (const lang of ['en', 'hi'] as const) {
    for (const key of ['ui.summary_note', 'ui.summary_pending_hint']) {
      assert.doesNotMatch(t(key, {}, lang), /below|नीचे/, `${key} ${lang}`);
      assert.match(t(key, {}, lang), /above|ऊपर/, `${key} ${lang}`);
    }
  }
  for (const key of ['ui.who_said_what', 'ui.statements', 'ui.statements.one']) {
    for (const lang of ['en', 'hi'] as const) assert.equal(hasText(key, lang), false, `${key}: the fold is gone, and its words with it`);
  }
});

// ---- summary_planned (D's field, agreed 6 Dec): the summary is awaited under the statements ----

function upTo(list: StreamEvent[], kind: string, stage?: string): StreamEvent[] {
  const at = list.findIndex((event) => event.event === kind && (stage === undefined || (event.event === 'stage' && event.data.stage === stage)));
  assert.ok(at !== -1, `${kind} ${stage ?? ''}`);
  return list.slice(0, at + 1);
}

test('summary_planned on the first stage event is kept for the whole answer', () => {
  assert.equal(foldEvents(WITH_SUMMARY.slice(0, 1)).summaryPlanned, true);
  assert.equal(foldEvents(WITH_SUMMARY).summaryPlanned, true);
  assert.equal(foldEvents(recordedStream('answer')).summaryPlanned, false, 'no field, no plan');
  const plain = events(withSummary(ANSWER, { planned: false }));
  assert.equal(foldEvents(plain).summaryPlanned, false);
});

test('with a plan, the summary is awaited from the first statement until it comes', () => {
  const firstSentence = foldEvents(upTo(WITH_SUMMARY, 'sentence'));
  assert.equal(waitsForSummary(firstSentence), true);
  assert.equal(summaryStarted(firstSentence), false, 'more statements may still come');
  const writing = foldEvents(upTo(WITH_SUMMARY, 'stage', 'summary'));
  assert.equal(waitsForSummary(writing), true);
  assert.equal(summaryStarted(writing), true, 'every statement is in once the summary is being written');
  assert.equal(waitsForSummary(foldEvents(upTo(WITH_SUMMARY, 'summary'))), false, 'the summary came');
  assert.equal(waitsForSummary(foldEvents(WITH_SUMMARY.slice(0, 2))), false, 'nothing to sum up before a statement');
});

test('with a plan and no summary, done ends the wait and the answer is as before', () => {
  const late = events(withSummary(ANSWER, { texts: [] }));
  assert.equal(waitsForSummary(foldEvents(late.slice(0, -1))), true, 'still waiting just before done');
  const ended = foldEvents(late);
  assert.equal(waitsForSummary(ended), false);
  assert.equal(shownSummary(ended), null);
  assert.deepEqual(ended.sentences, foldEvents(recordedStream('answer')).sentences);
});

test('without a plan nothing is awaited', () => {
  const plain = events(withSummary(ANSWER, { planned: false }));
  for (let i = 1; i <= plain.length; i += 1) {
    assert.equal(waitsForSummary(foldEvents(plain.slice(0, i))), false, String(i));
  }
});

test('a plan never awaits a summary for a list or passages', () => {
  const planned = foldEvents(upTo(WITH_SUMMARY, 'sentence'));
  assert.equal(waitsForSummary({ ...planned, list: { kind: 'deity', total: 1, rows: [], complete: true } }), false);
});

// ---- the server's own stream (X8.2) ----
// A real answer with a summary: request 47ebdc6061fb49fcbfbb94e81fb8d0c6, recorded by Brain from
// the server on 6 Dec at 20:04 IST. The recording holds library text and stays outside Git; what
// stands here is its order and its keys only. Its statements are one entry, however many came.

const SERVER_ORDER = [
  'approved_exact:start',
  'approved_exact:done',
  'understand:start',
  'understand:done',
  'approved:start',
  'approved:done',
  'search:start',
  'search:done',
  'select:start',
  'select:done',
  'write:start',
  'sentence…',
  'write:done',
  'references',
  'summary:start',
  'summary:done',
  'summary',
  'done',
];

const SERVER_KEYS: Record<string, string> = {
  'first stage': 'count,elapsed_ms,message_key,request_id,stage,status,summary_planned',
  stage: 'count,elapsed_ms,message_key,request_id,stage,status',
  sentence: 'sentence,works',
  references: 'reference_numbers,references,related',
  summary: 'request_id,sentences',
  'summary sentence': 'rests_on,text',
  done: 'approved_answer_id,decision,fixed_text,language,request_id',
};

function order(stream: readonly RecordedEvent[]): string[] {
  const out: string[] = [];
  for (const event of stream) {
    const entry = event.event === 'stage' ? `${String(event.data.stage)}:${String(event.data.status)}` : event.event === 'sentence' ? 'sentence…' : event.event;
    if (entry !== 'sentence…' || out.at(-1) !== 'sentence…') out.push(entry);
  }
  return out;
}

function keysOf(stream: readonly RecordedEvent[]): Record<string, string> {
  const keys = (data: object | undefined) => Object.keys(data ?? {}).sort().join(',');
  const find = (kind: string) => stream.find((event) => event.event === kind)?.data;
  const stages = stream.filter((event) => event.event === 'stage');
  const summary = find('summary') as { sentences?: object[] } | undefined;
  return {
    'first stage': keys(stages[0]?.data),
    stage: keys(stages[1]?.data),
    sentence: keys(find('sentence')),
    references: keys(find('references')),
    summary: keys(summary),
    'summary sentence': keys(summary?.sentences?.[0]),
    done: keys(find('done')),
  };
}

/** The fake's answer in the server's order: the two silent approved-answer lookups added, so the
 *  plan rides on `approved_exact`, a stage the page draws no line for. */
function serverShaped(): RecordedEvent[] {
  const lookup = (stage: string, status: 'start' | 'done'): RecordedEvent => ({
    event: 'stage',
    data: { request_id: 'req-invented-0001', stage, status, message_key: `stage.${stage}`, elapsed_ms: status === 'done' ? 3 : null, count: null },
  });
  const understood = ANSWER.findIndex((event) => event.event === 'stage' && event.data.stage === 'understand' && event.data.status === 'done');
  return withSummary([
    lookup('approved_exact', 'start'),
    lookup('approved_exact', 'done'),
    ...ANSWER.slice(0, understood + 1),
    lookup('approved', 'start'),
    lookup('approved', 'done'),
    ...ANSWER.slice(understood + 1),
  ]);
}

test("the fake's summary answer has the server's order and keys", () => {
  const fake = new Map(summaryStreams(STREAMS)).get('summary') ?? [];
  const silent = (entry: string) => entry.startsWith('approved_exact:') || entry.startsWith('approved:');
  assert.deepEqual(order(fake), SERVER_ORDER.filter((entry) => !silent(entry)), 'the fake has no approved-answer lookups');
  assert.deepEqual(keysOf(fake), SERVER_KEYS);
  const summaryDone = fake.find((event) => event.event === 'stage' && event.data.stage === 'summary' && event.data.status === 'done');
  assert.equal(summaryDone?.data.count, SUMMARY_TEXTS.length, "the server's stage done counts the summary's sentences");
});

test("in the server's order the page awaits the summary from the first statement until it comes", () => {
  const stream = serverShaped();
  assert.deepEqual(order(stream), SERVER_ORDER);
  assert.deepEqual(keysOf(stream), SERVER_KEYS);
  const page = events(stream);
  const firstSentence = stream.findIndex((event) => event.event === 'sentence');
  const references = stream.findIndex((event) => event.event === 'references');
  const summaryStart = stream.findIndex((event) => event.event === 'stage' && event.data.stage === 'summary' && event.data.status === 'start');
  const summary = stream.findIndex((event) => event.event === 'summary');
  assert.ok(firstSentence > 0 && references > firstSentence && summaryStart > references && summary > summaryStart);
  for (let i = 0; i < page.length; i += 1) {
    const view = foldEvents(page.slice(0, i + 1));
    const where = `after event ${i + 1} (${order(stream.slice(0, i + 1)).at(-1) ?? ''})`;
    assert.equal(view.summaryPlanned, true, `the plan rides on the silent first stage, ${where}`);
    assert.equal(waitsForSummary(view), i >= firstSentence && i < summary, where);
    assert.equal(summaryStarted(view), i >= summaryStart, where);
    assert.equal(answerReady(view), i >= references, `every statement is in once the references came, ${where}`);
    assert.equal(shownSummary(view) !== null, i >= summary, where);
  }
  const ended = foldEvents(page);
  assert.equal(ended.phase, 'done');
  const shown = shownSummary(ended);
  assert.ok(shown !== null);
  for (const sentence of shown.sentences) {
    for (const n of sentence.rests_on) {
      assert.ok(ended.sentences[n - 1] !== undefined, `rests_on ${n} is a statement as it arrived`);
    }
  }
});
