// The twenty questions of session D's gate, as the page receives them (fixtures/gate_streams.json,
// made by fixtures/gate_streams.py from the gate's recorded replies). Each must fold to the gate's
// kept outcome, and every line the page shows on the way must be a text of its own.

import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import { SILENT_STAGES, canAskDetailed, canReport, foldEvents, markers } from '../src/stream/answer.ts';
import type { AnswerView } from '../src/stream/answer.ts';
import { toStreamEvent } from '../src/stream/events.ts';
import type { StreamEvent } from '../src/stream/events.ts';
import { hasText, stageText } from '../src/strings.ts';

interface GateStream {
  qid: string;
  question: string;
  kept: { decision: string; sentences: number; references: string[] };
  events: { event: string; data: unknown }[];
}

const GATE = JSON.parse(readFileSync(new URL('./fixtures/gate_streams.json', import.meta.url), 'utf-8')) as {
  streams: GateStream[];
};

function events(stream: GateStream): StreamEvent[] {
  return stream.events.map((line) => {
    const event = toStreamEvent(line.event, JSON.stringify(line.data));
    assert.ok(event !== null, `${stream.qid}: the page knows the kind ${line.event}`);
    return event;
  });
}

function folded(stream: GateStream): AnswerView {
  return foldEvents(events(stream));
}

test('the gate has twenty streams: answers, partial answers, declines and small talk', () => {
  assert.equal(GATE.streams.length, 20);
  const decisions = GATE.streams.map((s) => s.kept.decision);
  for (const decision of ['answered', 'partial', 'declined']) {
    assert.ok(decisions.includes(decision), decision);
  }
});

test('each gate stream folds to its kept decision, sentences and references, with every marker listed', () => {
  for (const stream of GATE.streams) {
    const view = folded(stream);
    assert.equal(view.phase, 'done', stream.qid);
    assert.equal(view.decision, stream.kept.decision, stream.qid);
    assert.equal(view.sentences.length, stream.kept.sentences, stream.qid);
    assert.deepEqual(
      view.references.map((r) => `${r.mantra_id}|${r.work_id}`),
      stream.kept.references,
      stream.qid,
    );
    for (const sentence of view.sentences) {
      const shown = markers(sentence, view.numbers);
      assert.ok(shown.length > 0, `${stream.qid}: a sentence without a marker`);
      assert.ok(shown.every((n) => n >= 1 && n <= view.references.length), `${stream.qid}: a marker past the list`);
    }
  }
});

test('no gate stage would show as "Working": each has a text, or is a silent lookup', () => {
  for (const stream of GATE.streams) {
    for (const line of stream.events) {
      if (line.event !== 'stage') continue;
      const stage = (line.data as { stage: string }).stage;
      assert.ok(hasText(`stage.${stage}`) || SILENT_STAGES.has(stage), `${stream.qid}: no text for ${stage}`);
    }
  }
});

test('a partial answer keeps its line, a decline its fixed reply, and only answers offer the detailed answer', () => {
  for (const stream of GATE.streams) {
    const view = folded(stream);
    const decision = stream.kept.decision;
    if (decision === 'partial') assert.ok(view.fixedText !== null && view.sentences.length > 0, stream.qid);
    if (decision === 'declined') assert.ok(view.fixedText !== null && view.references.length === 0, stream.qid);
    assert.equal(canAskDetailed(view), decision === 'answered' || decision === 'partial', stream.qid);
    assert.equal(canReport(view), true, stream.qid);
  }
});

test('a count of one reads in the singular, in English and in Hindi', () => {
  // The gate's own lines: g03 chose one passage, g15 found one.
  const lines = GATE.streams
    .flatMap((stream) => folded({ ...stream, events: stream.events.filter((e) => e.event === 'stage') }).stages)
    .filter((line) => line.status === 'done' && line.count === 1);
  const english = new Set(lines.map((line) => stageText(line, 'en')));
  assert.ok(english.has('Chose 1 passage'), [...english].join(', '));
  assert.ok(english.has('Found 1 passage'), [...english].join(', '));
  assert.ok(![...english].some((text) => /\b1 passages\b/.test(text)));
  const hindi = new Set(lines.map((line) => stageText(line, 'hi')));
  assert.ok(hindi.has('1 अंश चुना गया') && hindi.has('1 अंश मिला'), [...hindi].join(', '));
  const two = { stage: 'select', status: 'done' as const, count: 2, messageKey: null };
  assert.equal(stageText(two, 'en'), 'Chose 2 passages');
  assert.equal(stageText({ ...two, count: 0 }, 'en'), 'Chose 0 passages');
});
