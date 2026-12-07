import assert from 'node:assert/strict';
import { test } from 'node:test';

import type { AnswerView } from '../src/stream/answer.ts';
import {
  EMPTY_VIEW,
  canAskDetailed,
  canReport,
  commentatorBlocks,
  currentStage,
  foldEvent,
  foldEvents,
  inPlanOrder,
  markers,
  shownFixedText,
  stillWorking,
} from '../src/stream/answer.ts';
import type { StreamEvent } from '../src/stream/events.ts';
import { KEY_GENERIC, toStreamEvent } from '../src/stream/events.ts';
import { STREAMS, recordedStream } from './recorded.ts';

// Hand-made events, invented text only, for shapes not yet in the recorded streams.
function stage(name: string, status: 'start' | 'done', count: number | null = null): StreamEvent {
  return {
    event: 'stage',
    data: {
      request_id: 'req-made-1',
      stage: name,
      status,
      message_key: `stage.${name}`,
      elapsed_ms: null,
      count,
    },
  };
}

function sentence(text: string, passageId: string, works: string[]): StreamEvent {
  return {
    event: 'sentence',
    data: {
      sentence: {
        text,
        citations: [{ passage_id: passageId, cited_text: 'An invented span.', start_block: 0, end_block: 1 }],
        checks: { id_ok: true, span_ok: true, support: 'supported' },
      },
      works,
    },
  };
}

function done(decision: 'answered' | 'partial' | 'declined' | 'approved' | 'blocked', fixed: string | null = null): StreamEvent {
  return {
    event: 'done',
    data: {
      request_id: 'req-made-1',
      decision,
      language: 'en',
      approved_answer_id: decision === 'approved' ? 'approved-invented-1' : null,
      fixed_text: fixed,
    },
  };
}

function ref(mantraId: string, workId: string | null): { mantra_id: string; work_id: string | null; display: string } {
  return { mantra_id: mantraId, work_id: workId, display: `Invented Veda ${mantraId}` };
}

test('every recorded event is a kind the page knows', () => {
  for (const name of STREAMS.keys()) {
    assert.doesNotThrow(() => recordedStream(name), name);
  }
});

test('the recorded answer shows two sentences in order, with markers 1 and 2', () => {
  const view = foldEvents(recordedStream('answer'));
  assert.equal(view.phase, 'done');
  assert.equal(view.decision, 'answered');
  assert.equal(view.requestId, 'req-invented-0001');
  assert.equal(view.sentences.length, 2);
  assert.match(view.sentences[0]?.text ?? '', /lamp is lit at dawn/);
  assert.deepEqual(
    view.sentences.map((s) => markers(s, view.numbers)),
    [[1], [2]],
  );
  assert.equal(view.references.length, 2);
  assert.equal(view.related.length, 1);
  assert.equal(view.fixedText, null);
});

test('the recorded answer arrives sentence by sentence, before the references', () => {
  const views: AnswerView[] = [];
  recordedStream('answer').reduce((view, event) => {
    const next = foldEvent(view, event);
    views.push(next);
    return next;
  }, EMPTY_VIEW);
  const counts = views.map((view) => view.sentences.length);
  assert.deepEqual([...new Set(counts)], [0, 1, 2]);
  const firstWithReferences = views.findIndex((view) => view.references.length > 0);
  const lastSentence = counts.lastIndexOf(1) + 1;
  assert.ok(firstWithReferences > lastSentence, 'markers come after the sentences');
});

test('the recorded stages make one line each, in order, and end done', () => {
  const view = foldEvents(recordedStream('answer'));
  assert.deepEqual(
    view.stages.map((line) => [line.stage, line.status]),
    [
      ['understand', 'done'],
      ['search', 'done'],
      ['select', 'done'],
      ['write', 'done'],
    ],
  );
});

test('progress lines show only until the first part of the answer arrives', () => {
  const events = recordedStream('answer');
  const beforeSentence = foldEvents(events.slice(0, 6));
  assert.equal(stillWorking(beforeSentence), true);
  const afterSentence = foldEvents(events.slice(0, 8));
  assert.equal(stillWorking(afterSentence), false);
});

test('the recorded clarify ending gives the question and its choices', () => {
  const view = foldEvents(recordedStream('clarify'));
  assert.equal(view.decision, 'clarify');
  assert.equal(view.clarify?.options.length, 2);
  assert.equal(view.sentences.length, 0);
});

test('the recorded not-found ending shows the fixed text as given and nothing else', () => {
  const view = foldEvents(recordedStream('not_found'));
  assert.equal(view.decision, 'declined');
  assert.equal(view.fixedText, 'This invented reply stands in for the fixed not-found text.');
  assert.equal(view.references.length, 0);
});

test('the recorded error ending shows its fixed text', () => {
  const view = foldEvents(recordedStream('error'));
  assert.equal(view.phase, 'error');
  assert.equal(view.fixedText, 'This invented reply stands in for the fixed error text.');
  assert.equal(view.messageKey, null);
});

test('recorded partial: its sentence, then the fixed partial line', () => {
  const view = foldEvents(recordedStream('partial'));
  assert.equal(view.decision, 'partial');
  assert.equal(view.sentences.length, 1);
  assert.ok(view.fixedText);
});

test('recorded approved: decision approved with its approved answer ID', () => {
  const view = foldEvents(recordedStream('approved'));
  assert.equal(view.decision, 'approved');
  assert.equal(view.approvedAnswerId, 'approved-invented-1');
  assert.equal(view.sentences.length, 1);
});

test('recorded deep answer: stage counts, two parts, one sentence each, two related', () => {
  const view = foldEvents(recordedStream('deep'));
  assert.deepEqual(
    view.stages.map((line) => [line.stage, line.count]),
    [
      ['plan', 2],
      ['search', 120],
      ['read', 42],
      ['write', 6],
      ['check', 5],
    ],
  );
  assert.deepEqual(
    view.parts.map((part) => part.number),
    [1, 2],
  );
  assert.deepEqual(
    commentatorBlocks(view.sentences).map((block) => block.part),
    [1, 2],
  );
  assert.equal(view.related.length, 2);
});

test('a deep answer that ends partial keeps its parts and its line, with no detailed answer offered', () => {
  // C's fac1f1b: the second round's cut-off writer makes a deep answer partial; no recorded
  // stream ends so, so the recorded deep answer's done is made partial.
  const events = recordedStream('deep');
  const last = events.at(-1);
  if (last?.event !== 'done') throw new Error('the recorded deep answer ends in done');
  const view = foldEvents([
    ...events.slice(0, -1),
    { event: 'done', data: { ...last.data, decision: 'partial', fixed_text: 'An invented partial line.' } },
  ]);
  assert.equal(view.decision, 'partial');
  assert.equal(view.fixedText, 'An invented partial line.');
  assert.deepEqual(
    view.parts.map((part) => part.number),
    [1, 2],
  );
  assert.equal(view.sentences.length, 2);
  assert.equal(canAskDetailed(view), false);
});

test('recorded list: every stored name with its count, and how many more', () => {
  const view = foldEvents(recordedStream('list'));
  assert.ok(view.list);
  assert.equal(view.list.total, 39);
  assert.equal(view.list.complete, false);
  const hidden = view.list.rows.map((row) => row.count - row.references.length);
  assert.ok(hidden.some((n) => n > 0), 'a row shows fewer mantras than it counts');
  assert.ok(view.fixedText);
});

test('recorded decline with related mantras: no source, two related', () => {
  const view = foldEvents(recordedStream('declined_related'));
  assert.equal(view.decision, 'declined');
  assert.equal(view.references.length, 0);
  assert.equal(view.related.length, 2);
});

test('recorded passages-only reply: the passage with its reference, and the line', () => {
  const view = foldEvents(recordedStream('passages'));
  assert.equal(view.passages.length, 1);
  assert.ok(view.passages[0]?.reference.display);
  assert.ok(view.fixedText);
});

test('recorded error after a sentence: the sentence is cleared', () => {
  const events = recordedStream('error_after_sentences');
  assert.equal(foldEvents(events.slice(0, -1)).sentences.length, 1);
  const view = foldEvents(events);
  assert.equal(view.phase, 'error');
  assert.equal(view.sentences.length, 0);
  assert.ok(view.fixedText);
});

test('recorded blocked: only the fixed text', () => {
  const view = foldEvents(recordedStream('blocked'));
  assert.equal(view.decision, 'blocked');
  assert.ok(view.fixedText);
  assert.equal(view.sentences.length, 0);
});

test('an error after sentences clears what was shown', () => {
  const view = foldEvents([
    stage('write', 'start'),
    sentence('An invented first point.', 'p-made-1', ['WorkA']),
    { event: 'error', data: { request_id: 'req-made-1', fixed_text: null, message_key: KEY_GENERIC } },
  ]);
  assert.equal(view.phase, 'error');
  assert.equal(view.sentences.length, 0);
  assert.equal(view.messageKey, KEY_GENERIC);
});

test('an error without a fixed text or a key falls back to the generic key', () => {
  const view = foldEvent(EMPTY_VIEW, { event: 'error', data: { request_id: 'r', fixed_text: null } });
  assert.equal(view.messageKey, KEY_GENERIC);
});

test('a stage count arrives on done and replaces the start line', () => {
  const view = foldEvents([stage('search', 'start'), stage('search', 'done', 227), stage('select', 'start')]);
  assert.deepEqual(
    view.stages.map((line) => [line.stage, line.status, line.count]),
    [
      ['search', 'done', 227],
      ['select', 'start', null],
    ],
  );
});

test('a stage that starts again keeps its one line in place, and the progress stays up (C4.4, a second write)', () => {
  const events = [
    stage('search', 'start'),
    stage('search', 'done', 12),
    stage('write', 'start'),
    stage('write', 'done'),
    stage('check', 'start'),
    stage('check', 'done', 4),
    stage('write', 'start'),
  ];
  const view = foldEvents(events);
  assert.deepEqual(
    view.stages.map((line) => [line.stage, line.status]),
    [
      ['search', 'done'],
      ['write', 'start'],
      ['check', 'done'],
    ],
  );
  assert.equal(currentStage(view)?.stage, 'write');
  assert.equal(stillWorking(view), true);
  const after = foldEvents([stage('write', 'done'), stage('check', 'start')], view);
  assert.equal(after.stages.filter((line) => line.stage === 'write').length, 1);
  assert.equal(currentStage(after)?.stage, 'check');
  assert.equal(stillWorking(after), true);
});

test('deep answer: each sentence belongs to the part announced before it', () => {
  const view = foldEvents([
    { event: 'part', data: { number: 1, question: 'An invented first part?' } },
    sentence('Invented point one.', 'p-1', ['WorkA']),
    sentence('Invented point two.', 'p-2', ['WorkA']),
    { event: 'part', data: { number: 2, question: 'An invented second part?' } },
    sentence('Invented point three.', 'p-3', ['WorkA']),
    done('answered'),
  ]);
  assert.deepEqual(
    view.sentences.map((s) => s.part),
    [1, 1, 2],
  );
  const blocks = commentatorBlocks(view.sentences);
  assert.deepEqual(
    blocks.map((b) => [b.part, b.sentences.length]),
    [
      [1, 2],
      [2, 1],
    ],
  );
});

test('a new commentator block starts when the cited works change', () => {
  const view = foldEvents([
    sentence('Invented A one.', 'p-1', ['WorkA']),
    sentence('Invented A two.', 'p-2', ['WorkA']),
    sentence('Invented B one.', 'p-3', ['WorkB']),
    sentence('Invented A again.', 'p-4', ['WorkA']),
  ]);
  assert.deepEqual(
    commentatorBlocks(view.sentences).map((b) => [b.works.join('+'), b.sentences.length]),
    [
      ['WorkA', 2],
      ['WorkB', 1],
      ['WorkA', 1],
    ],
  );
});

test('a sentence that cites two passages of one reference gets one marker', () => {
  const event: StreamEvent = {
    event: 'sentence',
    data: {
      sentence: {
        text: 'An invented point from two places.',
        citations: [
          { passage_id: 'p-x', cited_text: 'One.', start_block: 0, end_block: 1 },
          { passage_id: 'p-y', cited_text: 'Two.', start_block: 1, end_block: 2 },
          { passage_id: 'p-z', cited_text: 'Three.', start_block: 0, end_block: 1 },
        ],
        checks: { id_ok: true, span_ok: true, support: 'supported' },
      },
      works: ['WorkA', 'WorkB'],
    },
  };
  const view = foldEvent(EMPTY_VIEW, event);
  const shown = view.sentences[0];
  assert.ok(shown);
  assert.deepEqual(markers(shown, { 'p-x': 2, 'p-y': 2, 'p-z': 1 }), [1, 2]);
  assert.deepEqual(markers(shown, {}), []);
});

test('a partial answer keeps its sentences and the fixed partial line', () => {
  const view = foldEvents([
    sentence('An invented answered part.', 'p-1', ['WorkA']),
    done('partial', 'Invented partial line.'),
  ]);
  assert.equal(view.decision, 'partial');
  assert.equal(view.sentences.length, 1);
  assert.equal(view.fixedText, 'Invented partial line.');
});

test('a partial answer keeps its line in the view, and the page draws it nowhere (D-79, X8.5)', () => {
  const partial = foldEvents([sentence('An invented answered part.', 'p-1', ['WorkA']), done('partial', 'Invented partial line.')]);
  assert.equal(partial.fixedText, 'Invented partial line.', 'the stream and the record still carry it');
  assert.equal(shownFixedText(partial), null);
  const recorded = foldEvents(recordedStream('partial'));
  assert.ok(recorded.fixedText !== null);
  assert.equal(shownFixedText(recorded), null);
  // An approved answer that was partial carries the same notice: not drawn either.
  const approved = foldEvents(recordedStream('approved_partial'));
  assert.equal(approved.decision, 'approved');
  assert.equal(approved.originalDecision, 'partial');
  assert.ok(approved.fixedText !== null);
  assert.equal(shownFixedText(approved), null);
  assert.equal(foldEvents(recordedStream('approved')).originalDecision, null, 'no field, none');
  // Every other fixed reply shows as given.
  for (const name of ['not_found', 'declined_related', 'blocked', 'list', 'passages']) {
    const view = foldEvents(recordedStream(name));
    assert.ok(view.fixedText !== null, name);
    assert.equal(shownFixedText(view), view.fixedText, name);
  }
  const declined = foldEvents([done('declined', 'Invented decline.')]);
  assert.equal(shownFixedText(declined), 'Invented decline.');
  assert.equal(shownFixedText(foldEvents([sentence('An invented point.', 'p-1', ['WorkA']), done('answered')])), null);
});

test('an approved answer carries its approved answer ID', () => {
  const view = foldEvents([sentence('An invented approved point.', 'p-1', ['WorkA']), done('approved')]);
  assert.equal(view.decision, 'approved');
  assert.equal(view.approvedAnswerId, 'approved-invented-1');
});

test('a decline with related mantras has related ones and no sources', () => {
  const view = foldEvents([
    {
      event: 'references',
      data: { references: [], related: [ref('1.2.3', null), ref('4.5.6', null)], reference_numbers: {} },
    },
    done('declined', 'Invented not-found text with related mantras.'),
  ]);
  assert.equal(view.references.length, 0);
  assert.equal(view.related.length, 2);
  assert.equal(view.decision, 'declined');
});

test('a list answer keeps every row as stored, with its count', () => {
  const view = foldEvents([
    stage('understand', 'start'),
    {
      event: 'list',
      data: {
        kind: 'metre',
        total: 14,
        rows: [
          { name: 'InventedMetre', count: 12, references: [ref('1.1.1', null), ref('1.1.2', null)] },
          { name: 'InventedMetre variant', count: 2, references: [ref('2.1.1', null)] },
        ],
        complete: false,
      },
    },
    done('answered', 'Invented line above the list.'),
  ]);
  assert.equal(view.list?.total, 14);
  assert.deepEqual(
    view.list?.rows.map((row) => [row.name, row.count]),
    [
      ['InventedMetre', 12],
      ['InventedMetre variant', 2],
    ],
  );
  assert.equal(view.fixedText, 'Invented line above the list.');
  assert.equal(stillWorking(view), false);
});

test('passages-only mode shows the passages with their references', () => {
  const view = foldEvents([
    {
      event: 'passages',
      data: {
        passages: [
          {
            passage_id: 'p-1',
            mantra_id: 'rig/1/2/3',
            work_id: 'WorkA',
            text: 'An invented stored passage.',
            reference: ref('1.2.3', 'WorkA'),
          },
        ],
      },
    },
    done('answered', 'Invented passages-only line.'),
  ]);
  assert.equal(view.passages.length, 1);
  assert.equal(view.passages[0]?.reference.display, 'Invented Veda 1.2.3');
});

test('the detailed answer is offered only after a normal answered or partial reply', () => {
  const offered = [...STREAMS.keys()].filter((name) => canAskDetailed(foldEvents(recordedStream(name))));
  assert.deepEqual(offered.sort(), ['answer', 'partial']);
  assert.equal(canAskDetailed(foldEvents(recordedStream('answer').slice(0, 9))), false, 'not before done');
});

test('a reply can be reported once it ended with a request ID, an error too', () => {
  for (const name of STREAMS.keys()) {
    assert.equal(canReport(foldEvents(recordedStream(name))), true, name);
  }
  assert.equal(canReport(foldEvents(recordedStream('answer').slice(0, 9))), false, 'not while it works');
  assert.equal(canReport(foldEvents([{ event: 'error', data: { request_id: '', fixed_text: null } }])), false);
});

test('nothing after done or error changes the view', () => {
  const finished = foldEvents([done('answered')]);
  assert.equal(foldEvent(finished, sentence('Too late.', 'p-1', ['WorkA'])), finished);
});

test('an unknown kind or broken JSON is skipped, not shown', () => {
  assert.equal(toStreamEvent('telemetry', '{}'), null);
  assert.equal(toStreamEvent('sentence', '{not json'), null);
  assert.equal(toStreamEvent('sentence', '[1,2]'), null);
});

test('the approved-answer lookups make no progress line, so a normal question shows no extra "Working"', () => {
  // C's D-64 stream on a miss: the early exact lookup, then the understand step, later the
  // approved step. Only the understand step is a line the reader sees.
  const view = foldEvents([
    stage('approved_exact', 'start'),
    stage('approved_exact', 'done'),
    stage('understand', 'start'),
    stage('understand', 'done'),
    stage('approved', 'start'),
    stage('approved', 'done'),
    stage('search', 'start'),
  ]);
  assert.deepEqual(
    view.stages.map((line) => line.stage),
    ['understand', 'search'],
  );
  assert.equal(view.requestId, 'req-made-1', 'a silent stage still carries the request ID');
  // On a hit the answer follows the lookup at once, with the committee's mark.
  const hit = foldEvents([
    stage('approved_exact', 'start'),
    stage('approved_exact', 'done'),
    sentence('An invented approved sentence.', 'p1', ['wa']),
    done('approved'),
  ]);
  assert.deepEqual(hit.stages, []);
  assert.equal(hit.decision, 'approved');
});

// M2, D-70, C's cfed4c7: a deep answer shown part by part. Parts come in plan order as each is
// checked; a part the gap round fills comes after later parts. The page draws plan order (C).
function part(number: number): StreamEvent {
  return { event: 'part', data: { number, question: `Invented part ${number}?` } };
}

const BY_PART: StreamEvent[] = [
  part(1),
  sentence('Invented sentence 1a.', 'p1', ['wa']),
  sentence('Invented sentence 1b.', 'p2', ['wa']),
  part(3),
  sentence('Invented sentence 3a.', 'p3', ['wb']),
  part(2), // filled by the gap round, after part 3
  sentence('Invented sentence 2a.', 'p4', ['wa']),
  done('answered'),
];

test('part by part: each sentence keeps its part, and plan order puts a gap-filled part in its place', () => {
  const view = foldEvents(BY_PART);
  assert.deepEqual(
    view.sentences.map((s) => [s.text, s.part]),
    [
      ['Invented sentence 1a.', 1],
      ['Invented sentence 1b.', 1],
      ['Invented sentence 3a.', 3],
      ['Invented sentence 2a.', 2],
    ],
    'as they came',
  );
  assert.deepEqual(
    inPlanOrder(view.sentences).map((s) => s.text),
    ['Invented sentence 1a.', 'Invented sentence 1b.', 'Invented sentence 2a.', 'Invented sentence 3a.'],
    'in plan order, each part in the order it came',
  );
  const plain = foldEvents([sentence('Invented one.', 'p1', ['wa']), sentence('Invented two.', 'p2', ['wb'])]);
  assert.deepEqual(inPlanOrder(plain.sentences), plain.sentences, 'a normal answer keeps its order');
});

// #137, D-70: session C sends the mantra line once, after the question is understood.
const MANTRAS = [
  { mantra_id: 'rig/1/2/3', display: 'Invented Veda 1.2.3', text: 'कखग॑ चछज॒' },
  { mantra_id: 'rig/1/2/4', display: 'Invented Veda 1.2.4', text: 'टठड॑' },
];

test('the mantra event is a known kind and folds into the mantra line, kept to the end', () => {
  const event = toStreamEvent('mantra', JSON.stringify({ mantras: MANTRAS }));
  assert.ok(event !== null, 'a kind the page knows');
  assert.deepEqual(EMPTY_VIEW.mantras, []);
  const early = foldEvents([stage('understand', 'start'), stage('understand', 'done'), event]);
  assert.equal(early.phase, 'waiting');
  assert.deepEqual(early.mantras, MANTRAS, 'in the order named, exactly as sent');
  const ended = foldEvents([event, sentence('An invented sentence.', 'p1', ['wa']), done('answered')]);
  assert.deepEqual(ended.mantras, MANTRAS, 'still there once the answer is done');
});

test('an error after the mantra line clears it with the rest of the answer', () => {
  const event = toStreamEvent('mantra', JSON.stringify({ mantras: MANTRAS }));
  assert.ok(event !== null);
  const failed = foldEvent(foldEvents([event]), {
    event: 'error',
    data: { request_id: 'req-made-1', fixed_text: null, message_key: KEY_GENERIC },
  });
  assert.equal(failed.phase, 'error');
  assert.deepEqual(failed.mantras, []);
});
