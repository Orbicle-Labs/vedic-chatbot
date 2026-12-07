// Session D's gate, as the page receives it (fixtures/gate_streams.json, made by
// fixtures/gate_streams.py from the gate's recorded replies): the twenty questions and the kept
// deep cases, and the kept named-mantra cases (M1: the mantra line above the answer). Each must
// fold to the gate's kept outcome, and every line the page shows on the way must be a text of its
// own.

import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import { SILENT_STAGES, canAskDetailed, canReport, foldEvents, markers, shownFixedText } from '../src/stream/answer.ts';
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

interface DeepStream extends GateStream {
  detailed: boolean;
  kept: GateStream['kept'] & { parts: number; shown_parts: number; button: boolean | null };
  plain_events?: GateStream['events']; // a detailed case: the plain answer its button sits under
}

interface NamedStream extends GateStream {
  kept: GateStream['kept'] & { mantra_line: string[] }; // the line's mantra IDs, as the gate keeps them
}

const GATE = JSON.parse(readFileSync(new URL('./fixtures/gate_streams.json', import.meta.url), 'utf-8')) as {
  streams: GateStream[];
  deep_streams: DeepStream[];
  named_streams: NamedStream[];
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
    if (decision === 'partial') assert.equal(shownFixedText(view), null, `${stream.qid}: the line is kept, not drawn (X8.5)`);
    if (decision === 'declined') assert.ok(view.fixedText !== null && view.references.length === 0, stream.qid);
    if (decision === 'declined') assert.equal(shownFixedText(view), view.fixedText, stream.qid);
    assert.equal(canAskDetailed(view), decision === 'answered' || decision === 'partial', stream.qid);
    assert.equal(canReport(view), true, stream.qid);
  }
});

test('the gate keeps a theme question, its no-time twin and a press of the detailed button', () => {
  const qids = GATE.deep_streams.map((s) => s.qid);
  for (const qid of ['g21', 'g22', 'g23']) assert.ok(qids.includes(qid), qid);
  assert.ok(GATE.deep_streams.some((s) => s.detailed && s.plain_events !== undefined));
});

test('each deep stream folds to its kept decision, sentences and references, under its kept parts', () => {
  for (const stream of GATE.deep_streams) {
    const view = folded(stream);
    assert.equal(view.phase, 'done', stream.qid);
    assert.equal(view.decision, stream.kept.decision, stream.qid);
    assert.equal(view.sentences.length, stream.kept.sentences, stream.qid);
    assert.deepEqual(
      view.references.map((r) => `${r.mantra_id}|${r.work_id}`),
      stream.kept.references,
      stream.qid,
    );
    // One part per heading the page draws: the gate's shown_parts, each with a question and a
    // sentence under it, and no sentence outside a part.
    assert.equal(view.parts.length, stream.kept.shown_parts, stream.qid);
    assert.ok(view.parts.length <= stream.kept.parts, stream.qid);
    assert.ok(view.parts.every((part) => part.question.trim() !== ''), `${stream.qid}: an empty heading`);
    assert.ok(view.sentences.every((s) => s.part !== null), `${stream.qid}: a sentence outside a part`);
    assert.deepEqual(
      [...new Set(view.sentences.map((s) => s.part))],
      view.parts.map((part) => part.number),
      `${stream.qid}: a part with no sentence, or out of order`,
    );
    if (stream.kept.decision === 'partial') assert.ok(view.fixedText !== null, stream.qid);
    for (const sentence of view.sentences) {
      const shown = markers(sentence, view.numbers);
      assert.ok(shown.length > 0, `${stream.qid}: a sentence without a marker`);
      assert.ok(shown.every((n) => n >= 1 && n <= view.references.length), `${stream.qid}: a marker past the list`);
    }
  }
});

test('no deep stage would show as "Working": each has a text, or is a silent lookup', () => {
  for (const stream of GATE.deep_streams) {
    for (const line of [...(stream.plain_events ?? []), ...stream.events]) {
      if (line.event !== 'stage') continue;
      const stage = (line.data as { stage: string }).stage;
      assert.ok(hasText(`stage.${stage}`) || SILENT_STAGES.has(stage), `${stream.qid}: no text for ${stage}`);
    }
  }
});

test('a press of the detailed button sits under a plain answer that offers it, and no deep answer offers it again', () => {
  for (const stream of GATE.deep_streams) {
    const view = folded(stream);
    assert.equal(canAskDetailed(view), false, stream.qid);
    assert.equal(canReport(view), true, stream.qid);
    if (!stream.detailed) continue;
    assert.ok(stream.plain_events !== undefined, stream.qid);
    const plain = folded({ ...stream, events: stream.plain_events });
    assert.equal(canAskDetailed(plain), true, `${stream.qid}: the plain answer offers no button`);
    assert.equal(stream.kept.button, true, stream.qid);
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

// M1, #137: the gate's named-mantra case g24 (D's 36dbfdf), a real recording of the mantra line.
test('the gate keeps a named-mantra case, g24, with its mantra line', () => {
  const qids = GATE.named_streams.map((s) => s.qid);
  assert.ok(qids.includes('g24'), qids.join(', '));
  for (const stream of GATE.named_streams) {
    assert.ok(stream.kept.mantra_line.length > 0, `${stream.qid}: a named case keeps its line`);
  }
});

test('each named stream sends one mantra line, before anything shown, and folds to its kept outcome', () => {
  for (const stream of GATE.named_streams) {
    const all = events(stream);
    const kinds = all.map((event) => event.event);
    assert.equal(kinds.filter((kind) => kind === 'mantra').length, 1, `${stream.qid}: once`);
    const at = kinds.indexOf('mantra');
    for (const shown of ['sentence', 'part', 'passages', 'list', 'references', 'clarify'] as const) {
      const first = kinds.indexOf(shown);
      assert.ok(first === -1 || at < first, `${stream.qid}: the line comes before any ${shown}`);
    }
    const view = folded(stream);
    assert.equal(view.phase, 'done', stream.qid);
    assert.equal(view.decision, stream.kept.decision, stream.qid);
    assert.equal(view.sentences.length, stream.kept.sentences, stream.qid);
    assert.deepEqual(
      view.references.map((r) => `${r.mantra_id}|${r.work_id}`),
      stream.kept.references,
      stream.qid,
    );
    assert.deepEqual(
      view.mantras.map((m) => m.mantra_id),
      stream.kept.mantra_line,
      `${stream.qid}: the line the gate keeps`,
    );
    for (const mantra of view.mantras) {
      assert.ok(mantra.display !== '' && mantra.text !== '', `${stream.qid}: a reference and a text`);
    }
  }
});

test('no stream of the twenty or the deep cases carries a mantra line', () => {
  for (const stream of [...GATE.streams, ...GATE.deep_streams]) {
    assert.ok(!stream.events.some((line) => line.event === 'mantra'), stream.qid);
  }
});
