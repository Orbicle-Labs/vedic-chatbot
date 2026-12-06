// X8.2: the summary on top of an answer, as the page folds it from the stream. Node alone.

import assert from 'node:assert/strict';
import { test } from 'node:test';

import { SUMMARY_TEXTS, summaryStreams, withSummary } from '../fake/summary.ts';
import type { RecordedEvent } from '../fake/replay.ts';
import {
  EMPTY_VIEW,
  currentStage,
  foldEvent,
  foldEvents,
  shownSummary,
  summaryStarted,
  waitsForSummary,
} from '../src/stream/answer.ts';
import { toStreamEvent } from '../src/stream/events.ts';
import type { StreamEvent } from '../src/stream/events.ts';
import { stageText, t } from '../src/strings.ts';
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

test('the fold label counts the statements in both languages', () => {
  assert.equal(t('ui.statements', { count: 1 }), '1 statement');
  assert.equal(t('ui.statements', { count: 5 }), '5 statements');
  assert.equal(t('ui.statements', { count: 5 }, 'hi'), '5 कथन');
});

// ---- summary_planned (D's field, agreed 6 Dec): the statements wait in the fold ----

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

test('with a plan, the statements wait from the first one until the summary comes', () => {
  const firstSentence = foldEvents(upTo(WITH_SUMMARY, 'sentence'));
  assert.equal(waitsForSummary(firstSentence), true);
  assert.equal(summaryStarted(firstSentence), false, 'more statements may still come');
  const writing = foldEvents(upTo(WITH_SUMMARY, 'stage', 'summary'));
  assert.equal(waitsForSummary(writing), true);
  assert.equal(summaryStarted(writing), true, 'every statement is in once the summary is being written');
  assert.equal(waitsForSummary(foldEvents(upTo(WITH_SUMMARY, 'summary'))), false, 'the summary came');
  assert.equal(waitsForSummary(foldEvents(WITH_SUMMARY.slice(0, 2))), false, 'nothing to hold before a statement');
});

test('with a plan and no summary, done ends the wait and the answer is as before', () => {
  const late = events(withSummary(ANSWER, { texts: [] }));
  assert.equal(waitsForSummary(foldEvents(late.slice(0, -1))), true, 'still waiting just before done');
  const ended = foldEvents(late);
  assert.equal(waitsForSummary(ended), false);
  assert.equal(shownSummary(ended), null);
  assert.deepEqual(ended.sentences, foldEvents(recordedStream('answer')).sentences);
});

test('without a plan nothing waits: the statements show as they arrive', () => {
  const plain = events(withSummary(ANSWER, { planned: false }));
  for (let i = 1; i <= plain.length; i += 1) {
    assert.equal(waitsForSummary(foldEvents(plain.slice(0, i))), false, String(i));
  }
});

test('a plan never holds a list or passages', () => {
  const planned = foldEvents(upTo(WITH_SUMMARY, 'sentence'));
  assert.equal(waitsForSummary({ ...planned, list: { kind: 'deity', total: 1, rows: [], complete: true } }), false);
});
