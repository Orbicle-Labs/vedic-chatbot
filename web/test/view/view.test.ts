// The React view, rendered to HTML for every recorded stream. Vite (a package the page already
// has) loads the .tsx components, so no test framework is needed: `npm run test:view`.

import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { after, before, test } from 'node:test';
import { fileURLToPath } from 'node:url';

import { createServer } from 'vite';
import type { ViteDevServer } from 'vite';

import type { AnswerView } from '../../src/stream/answer.ts';
import { canAskDetailed, foldEvents } from '../../src/stream/answer.ts';
import { toStreamEvent } from '../../src/stream/events.ts';
import type { StreamEvent } from '../../src/stream/events.ts';
import { withSummary } from '../../fake/summary.ts';
import type { SummaryOptions } from '../../fake/summary.ts';
import { STREAMS, recordedStream } from '../recorded.ts';
import type * as Render from './render.ts';

const root = fileURLToPath(new URL('../..', import.meta.url));
let vite: ViteDevServer;
let render: typeof Render;

before(async () => {
  vite = await createServer({
    root,
    appType: 'custom',
    logLevel: 'error',
    server: { middlewareMode: true, hmr: false, ws: false },
  });
  render = (await vite.ssrLoadModule('/test/view/render.ts')) as typeof Render;
});

after(async () => {
  await vite.close();
});

function card(view: AnswerView, options: Render.CardOptions = {}): string {
  return render.renderCard(view, options);
}

function shown(name: string, upTo?: number): string {
  const events = recordedStream(name);
  return card(foldEvents(upTo === undefined ? events : events.slice(0, upTo)));
}

function count(html: string, part: string): number {
  return html.split(part).length - 1;
}

test('the page opens with a question box and an Ask button', () => {
  const html = render.renderApp();
  assert.match(html, /<textarea[^>]*id="question"/);
  assert.match(html, /maxLength="1000"|maxlength="1000"/);
  assert.match(html, /<button type="submit"[^>]*>Ask<\/button>/);
});

test('the page carries the privacy line and a choice of English and Hindi', () => {
  const html = render.renderApp();
  assert.match(html, /class="privacy">Questions are stored to improve the service, so please do not enter personal details\.</);
  assert.match(html, /<button type="button" lang="en" aria-pressed="true">English<\/button>/);
  assert.match(html, /<button type="button" lang="hi" aria-pressed="false">हिन्दी<\/button>/);
});

test('in Hindi, the page own texts are Hindi while the answer stays as the API sent it', () => {
  const html = card(foldEvents(recordedStream('answer')), { lang: 'hi' });
  assert.match(html, /<h2>संदर्भ<\/h2>/);
  assert.match(html, />विस्तृत उत्तर<\/button>/);
  assert.match(html, />इस उत्तर की शिकायत करें<\/button>/);
  assert.match(html, /lamp is lit at dawn/, 'the sentence is the API text, untouched');
  assert.match(card(foldEvents(recordedStream('deep').slice(0, 4)), { lang: 'hi' }), /120 अंश मिले/);
});

test('while it works, the page shows the progress lines and nothing else', () => {
  const html = shown('answer', 6);
  assert.match(html, /class="progress"/);
  assert.match(html, /Understanding the question/);
  assert.match(html, /Searching the library/);
  assert.doesNotMatch(html, /class="sentence"/);
});

test('a second write (C4.4) draws no second line: "Writing" stands once, running again, in its first place', () => {
  const stage = (name: string, status: 'start' | 'done', count: number | null = null): StreamEvent => ({
    event: 'stage',
    data: { request_id: 'req-made-1', stage: name, status, message_key: `stage.${name}`, elapsed_ms: null, count },
  });
  const html = card(
    foldEvents([
      stage('search', 'start'),
      stage('search', 'done', 12),
      stage('write', 'start'),
      stage('write', 'done'),
      stage('check', 'start'),
      stage('check', 'done', 4),
      stage('write', 'start'),
    ]),
  );
  assert.equal(count(html, 'Writing'), 1);
  assert.equal(count(html, 'class="current"'), 1);
  assert.ok(html.indexOf('Writing') < html.indexOf('Checked 4 points'), 'the line keeps the place of its first start');
  assert.equal(count(html, 'class="progress"'), 1);
});

test('the answer: each sentence with its marker, then the numbered references and related mantras', () => {
  const html = shown('answer');
  assert.equal(count(html, 'class="sentence"'), 2);
  assert.match(html, /lamp is lit at dawn\.<button[^>]*class="marker"[^>]*>\[1\]<\/button>/);
  assert.match(html, /river wakes\.<button[^>]*class="marker"[^>]*>\[2\]<\/button>/);
  assert.match(html, /<h2>References<\/h2><ol><li value="1">Invented Veda 1\.2\.3 · Invented title, Invented author<\/li>/);
  assert.match(html, /<h2>Related mantras<\/h2>/);
  assert.doesNotMatch(html, /class="progress"/);
});

test('two commentators make two blocks, never one blended paragraph', () => {
  assert.equal(count(shown('answer'), 'class="block"'), 2);
});

test('a quote stays hidden until its marker is tapped', () => {
  assert.doesNotMatch(shown('answer'), /<q /);
});

test('the deep answer shows each part as a heading above its sentence', () => {
  const html = shown('deep');
  assert.equal(count(html, 'class="part"'), 2);
  assert.ok(html.indexOf('class="part"') < html.indexOf('class="sentence"'));
});

test('an approved answer carries the committee mark', () => {
  assert.match(shown('approved'), /class="approved">Approved by the review committee</);
});

test('an approved partial answer is drawn whole: mark, parts, commentators, markers; no notice (X8.5)', () => {
  // Audit 2.1: the stream the live path serves for an approved two-part partial answer
  // (tests/unit/api/test_approved_path.py checks that it is exactly that stream).
  const events = recordedStream('approved_partial');
  const view = foldEvents(events);
  const html = card(view);
  assert.match(html, /class="approved">Approved by the review committee</);
  assert.equal(count(html, 'class="part"'), 2);
  assert.equal(count(html, 'class="sentence"'), 3);
  assert.equal(count(html, 'class="block"'), 3, 'each commentator in a block of its own');
  // Every marker opens its own source: the numbers the references carry, in order.
  assert.match(html, /lamp is lit\.<button[^>]*class="marker"[^>]*>\[1\]<\/button>/);
  assert.match(html, /as care\.<button[^>]*class="marker"[^>]*>\[2\]<\/button>/);
  assert.match(html, /runs east\.<button[^>]*class="marker"[^>]*>\[1\]\[3\]<\/button>/);
  assert.match(html, /<li value="3">Invented Veda 1\.2\.4 · Work A<\/li>/);
  // D-79: the partial notice the stream still carries is not drawn, as on any partial answer.
  assert.doesNotMatch(html, /class="fixed/);
  assert.ok(!html.includes('This invented reply stands in for the fixed partial text.'));
  assert.doesNotMatch(html, />Detailed answer<\/button>/);
  const done = events.at(-1);
  assert.ok(done?.event === 'done' && done.data.original_decision === 'partial');
});

test('a partial answer shows its statements alone: its fixed line is not drawn, in either page language (X8.5)', () => {
  const view = foldEvents(recordedStream('partial'));
  assert.ok(view.fixedText !== null, 'the stream still carries it');
  for (const lang of ['en', 'hi'] as const) {
    const html = card(view, { lang });
    assert.equal(count(html, 'class="sentence"'), view.sentences.length, lang);
    assert.doesNotMatch(html, /class="fixed/, lang);
    assert.ok(!html.includes(view.fixedText), lang);
  }
  assert.ok(card(view).includes(DETAILED) && card(view).includes(REPORT), 'it ends as any answer');
  // Every other fixed reply shows as before.
  for (const name of ['not_found', 'declined_related', 'blocked']) {
    assert.match(shown(name), /<p class="fixed"[^>]*>This invented reply stands in/, name);
  }
});

test('a deep answer that ends partial keeps its parts, draws no partial line, and offers no detailed answer', () => {
  // C's fac1f1b: a second-round writer cut off makes a deep answer partial. No recorded stream
  // ends so, so the recorded deep answer's done is made partial, with an invented line.
  const events = recordedStream('deep');
  const last = events.at(-1);
  if (last?.event !== 'done') throw new Error('the recorded deep answer ends in done');
  const ending: StreamEvent = {
    event: 'done',
    data: { ...last.data, decision: 'partial', fixed_text: 'An invented partial line.' },
  };
  const html = card(foldEvents([...events.slice(0, -1), ending]));
  assert.equal(count(html, 'class="part"'), 2);
  assert.equal(count(html, 'class="sentence"'), 2);
  assert.doesNotMatch(html, /class="fixed|An invented partial line/);
  assert.doesNotMatch(html, />Detailed answer<\/button>/);
  assert.match(shown('answer'), />Detailed answer<\/button>/, 'the button is there under a normal answer');
});

test('a deep answer that shows fewer parts than its plan draws the parts it has, with no gap and no count', () => {
  // The pipeline sends only the parts with a shown sentence, under the plan's own numbers
  // (_shown_by_part). Here the plan made 3 parts, part 2 shows nothing, and the answer ends
  // partial: the page gets parts 1 and 3. Invented line; the rest is the recorded deep stream.
  const events = recordedStream('deep').map((event): StreamEvent => {
    if (event.event === 'stage' && event.data.stage === 'plan' && event.data.status === 'done') {
      return { event: 'stage', data: { ...event.data, count: 3 } };
    }
    if (event.event === 'part' && event.data.number === 2) {
      return { event: 'part', data: { ...event.data, number: 3 } };
    }
    if (event.event === 'done') {
      return { event: 'done', data: { ...event.data, decision: 'partial', fixed_text: 'An invented partial line.' } };
    }
    return event;
  });
  const view = foldEvents(events);
  assert.deepEqual(view.sentences.map((sentence) => sentence.part), [1, 3]);
  const html = card(view);
  assert.equal(count(html, 'class="part"'), 2);
  assert.ok(html.indexOf('>When is the invented lamp lit?</h3>') < html.indexOf('lamp is lit at dawn'));
  assert.ok(html.indexOf('lamp is lit at dawn') < html.indexOf('>When does the invented river wake?</h3>'));
  assert.ok(html.indexOf('>When does the invented river wake?</h3>') < html.indexOf('river wakes at noon'));
  assert.doesNotMatch(html, /class="fixed/, 'a partial line is not drawn');
  assert.doesNotMatch(html, /Split into|class="progress"/, 'the plan count is a progress line, gone once sentences show');
  const planned = events.findIndex((event) => event.event === 'stage' && event.data.stage === 'plan' && event.data.status === 'done');
  assert.match(card(foldEvents(events.slice(0, planned + 1))), /Split into 3 parts/, 'shown while it works');
});

test('a list: the line on top, the total, the first row open, and how many more', () => {
  const html = shown('list');
  assert.ok(html.indexOf('class="fixed"') < html.indexOf('class="list"'));
  assert.match(html, /39 mantras in all/);
  assert.match(html, /<details open="">/);
  assert.match(html, /and 36 more/);
});

test('a decline with related mantras: the fixed text and the mantras as buttons, no sources', () => {
  const html = shown('declined_related');
  assert.match(html, /class="fixed"/);
  assert.equal(count(html, '<li><button type="button">Invented Veda'), 2);
  assert.doesNotMatch(html, /References/);
  assert.doesNotMatch(html, /class="marker"/);
});

test('the plain not-found reply shows only its fixed text', () => {
  const html = shown('not_found');
  assert.match(html, /This invented reply stands in for the fixed not-found text\./);
  assert.doesNotMatch(html, /Related mantras|References/);
});

test('passages-only mode: each passage under its reference, and no second reference list', () => {
  const html = shown('passages');
  assert.match(html, /<figcaption>Invented Veda 1\.2\.3 · Invented title, Invented author<\/figcaption><blockquote>/);
  assert.doesNotMatch(html, /<h2>References<\/h2>/);
});

test('clarify: the question and one button per choice', () => {
  const html = shown('clarify');
  assert.match(html, /class="clarify"/);
  assert.equal(count(html, '<button type="button">The '), 2);
});

test('an error after a sentence: the sentence is gone, the safe text and Try again remain', () => {
  const html = shown('error_after_sentences');
  assert.match(html, /role="alert"/);
  assert.match(html, /This invented reply stands in for the fixed error text\./);
  assert.match(html, />Try again</);
  assert.doesNotMatch(html, /lamp is lit/);
});

test('blocked: the fixed text only', () => {
  const html = shown('blocked');
  assert.match(html, /This invented reply stands in for the fixed blocked text\./);
  assert.doesNotMatch(html, /class="sentence"|References/);
});

const DETAILED = '>Detailed answer</button>';
const REPORT = '>Report this answer</button>';

test('the detailed-answer button shows under a normal answer and a partial one only', () => {
  for (const name of ['answer', 'partial']) {
    assert.ok(shown(name).includes(DETAILED), name);
  }
  for (const name of ['deep', 'approved', 'list', 'passages', 'declined_related', 'not_found', 'clarify', 'blocked', 'error_after_sentences']) {
    assert.ok(!shown(name).includes(DETAILED), name);
  }
});

test('an answer that is already detailed offers no second detailed answer', () => {
  assert.ok(!card(foldEvents(recordedStream('answer')), { detailedTurn: true }).includes(DETAILED));
});

test('every ended answer has a report button, an error too, but not while it works', () => {
  for (const name of STREAMS.keys()) {
    assert.ok(shown(name).includes(REPORT), name);
  }
  assert.ok(!shown('answer', 8).includes(REPORT), 'not before done');
});

test('a refusal with a key shows the page own text for it', () => {
  const html = card(
    foldEvents([{ event: 'error', data: { request_id: '', fixed_text: null, message_key: 'mode.off' } }]),
  );
  assert.match(html, /The service is paused\. Please try later\./);
});

test('the answer carries its own language, so a Hindi answer is read with a Hindi voice', () => {
  const view = foldEvents(recordedStream('answer'));
  assert.match(card({ ...view, language: 'hi' }), /<div class="body" lang="hi">/);
  assert.match(card({ ...view, language: null }), /<div class="body">/);
  assert.doesNotMatch(card({ ...view, language: 'not a tag' }), /lang="not a tag"/);
  assert.doesNotMatch(card({ ...view, language: 'hi' }), /<p class="approved" lang=/, 'the page’s own labels keep the page’s language');
});

test('a Roman Hindi answer is tagged hi-Latn, so it is not read as Devanagari Hindi', () => {
  // Audit 2.4: done names the script when it is not the language's usual one.
  const events = recordedStream('answer');
  const last = events.at(-1);
  if (last?.event !== 'done') throw new Error('the recorded answer ends in done');
  const roman: StreamEvent = { event: 'done', data: { ...last.data, language: 'hi', script: 'Latn' } };
  const view = foldEvents([...events.slice(0, -1), roman]);
  assert.equal(view.script, 'Latn');
  assert.match(card(view), /<div class="body" lang="hi-Latn">/);
  assert.match(card(foldEvents(events)), /<div class="body" lang="en">/, 'no script: the language alone');
});

test('the question above a Roman Hindi answer is tagged hi-Latn too', () => {
  // X on 7dbedf2: the question line once took the language alone, so it said hi.
  const view = foldEvents(recordedStream('answer'));
  const tag = (language: string | null, script: string | null): string =>
    render.renderQuestion({ id: 1, question: 'Kya hai?', detailed: false, view: { ...view, language, script } });
  assert.match(tag('hi', 'Latn'), /<span lang="hi-Latn">Kya hai\?<\/span>/);
  assert.match(tag('hi', null), /<span lang="hi">Kya hai\?<\/span>/);
  assert.match(tag(null, null), /<span>Kya hai\?<\/span>/);
});

test('the source marker is a button that says what it opens', () => {
  const html = shown('answer');
  assert.match(html, /<button type="button" class="marker" aria-expanded="false" aria-label="Quoted text [\d, ]+">/);
});

test('the twenty gate streams draw as the page shows them: the answer in its language, the right buttons', () => {
  const gate = JSON.parse(readFileSync(new URL('../fixtures/gate_streams.json', import.meta.url), 'utf-8')) as {
    streams: { qid: string; kept: { decision: string }; events: { event: string; data: unknown }[] }[];
  };
  assert.equal(gate.streams.length, 20);
  for (const stream of gate.streams) {
    const events = stream.events
      .map((line) => toStreamEvent(line.event, JSON.stringify(line.data)))
      .filter((event): event is StreamEvent => event !== null);
    const view = foldEvents(events);
    const html = card(view);
    if (view.sentences.length > 0) assert.match(html, /<div class="body" lang="en">/, stream.qid);
    if (stream.kept.decision === 'partial') assert.doesNotMatch(html, /class="fixed/, `${stream.qid}: no partial line (X8.5)`);
    if (stream.kept.decision === 'declined') assert.match(html, /<p class="fixed" lang="en">/, stream.qid);
    assert.equal(/>Detailed answer</.test(html), canAskDetailed(view), stream.qid);
    assert.match(html, />Report this answer</, stream.qid);
    assert.doesNotMatch(html, /Working/, stream.qid);
  }
});

test('the gate’s named-mantra stream draws its mantra line first, tagged sa, above a partial answer', () => {
  // M1, #137: g24, recorded with the real models (D's 36dbfdf). The line's text is the invented
  // mantra's stored text, shown as it came.
  const gate = JSON.parse(readFileSync(new URL('../fixtures/gate_streams.json', import.meta.url), 'utf-8')) as {
    named_streams: { qid: string; kept: { decision: string }; events: { event: string; data: unknown }[] }[];
  };
  assert.ok(gate.named_streams.length >= 1);
  for (const stream of gate.named_streams) {
    const events = stream.events
      .map((line) => toStreamEvent(line.event, JSON.stringify(line.data)))
      .filter((event): event is StreamEvent => event !== null);
    const view = foldEvents(events);
    assert.ok(view.mantras.length > 0, stream.qid);
    const html = card(view);
    assert.match(html, /^<div class="answer"[^>]*><section class="mantra-line" aria-label="The mantra"><figure><figcaption>/, stream.qid);
    for (const mantra of view.mantras) {
      assert.ok(html.includes(`<figcaption>${mantra.display}</figcaption><p lang="sa">${mantra.text}</p>`), stream.qid);
    }
    assert.ok(html.indexOf('class="mantra-line"') < html.indexOf('class="sentence"'), stream.qid);
    if (stream.kept.decision === 'partial') assert.doesNotMatch(html, /class="fixed/, `${stream.qid}: no partial line (X8.5)`);
    assert.match(html, /<h2>References<\/h2>/, `${stream.qid}: the cited commentary is listed too`);
  }
});

test('the gate’s deep streams draw one heading per shown part, each above its sentences, with no detailed button', () => {
  const gate = JSON.parse(readFileSync(new URL('../fixtures/gate_streams.json', import.meta.url), 'utf-8')) as {
    deep_streams: {
      qid: string;
      kept: { decision: string; shown_parts: number };
      events: { event: string; data: unknown }[];
    }[];
  };
  assert.ok(gate.deep_streams.length >= 3);
  for (const stream of gate.deep_streams) {
    const events = stream.events
      .map((line) => toStreamEvent(line.event, JSON.stringify(line.data)))
      .filter((event): event is StreamEvent => event !== null);
    const view = foldEvents(events);
    const html = card(view);
    assert.equal(count(html, 'class="part"'), stream.kept.shown_parts, stream.qid);
    // Each heading comes before the first sentence of its own part.
    let from = 0;
    for (const part of view.parts) {
      const heading = html.indexOf('class="part"', from);
      const first = view.sentences.find((s) => s.part === part.number);
      assert.ok(heading >= 0 && first !== undefined, `${stream.qid}: part ${part.number}`);
      // Plain words of the sentence, which the HTML holds unescaped.
      const words = /[A-Za-z][A-Za-z ]{7,}/.exec(first.text)?.[0];
      assert.ok(words !== undefined, `${stream.qid}: part ${part.number} has no plain words`);
      const at = html.indexOf(words, heading);
      assert.ok(at > heading, `${stream.qid}: part ${part.number} drawn after its sentence`);
      from = at;
    }
    if (stream.kept.decision === 'partial') assert.doesNotMatch(html, /class="fixed/, `${stream.qid}: no partial line (X8.5)`);
    assert.doesNotMatch(html, />Detailed answer</, stream.qid);
    assert.match(html, />Report this answer</, stream.qid);
    assert.doesNotMatch(html, /Working/, stream.qid);
  }
});

// Red-team r122, r132 and r142 (X3.1): a tag in a question must show as text and never run.
// The page sets no raw HTML anywhere, so React escapes every text; this holds it so.
const TAG = '<script>alert("invented")</script><img src=x onerror=alert(1)>';

test('a tag in an answer, a fixed reply, a clarifying question or a reference shows as text and never runs', () => {
  const view = foldEvents(recordedStream('answer'));
  const tagged: AnswerView = {
    ...view,
    sentences: view.sentences.map((sentence) => ({ ...sentence, text: `${sentence.text} ${TAG}` })),
    references: view.references.map((reference) => ({ ...reference, display: `${reference.display} ${TAG}` })),
    clarify: { question: `Which invented lamp? ${TAG}`, options: [TAG] },
    fixedText: `An invented fixed reply. ${TAG}`,
  };
  const html = card(tagged);
  assert.doesNotMatch(html, /<script|<img/);
  assert.ok(count(html, '&lt;script&gt;alert(&quot;invented&quot;)&lt;/script&gt;') >= 4, 'every place shows the tag as text');
});

test('a deep answer shown part by part is drawn in plan order, a gap-filled part in its place', () => {
  // M2, C's cfed4c7 behind by_part: part 2 comes last, from the gap round. The page draws 1, 2, 3.
  const part = (number: number): StreamEvent => ({ event: 'part', data: { number, question: `Invented part ${number}?` } });
  const sentence = (text: string, passageId: string): StreamEvent => ({
    event: 'sentence',
    data: {
      sentence: {
        text,
        citations: [{ passage_id: passageId, cited_text: 'An invented span.', start_block: 0, end_block: 1 }],
        checks: { id_ok: true, span_ok: true, support: 'supported' },
      },
      works: ['w-invented'],
    },
  });
  const html = card(
    foldEvents([part(1), sentence('Invented one.', 'p1'), part(3), sentence('Invented three.', 'p3'), part(2), sentence('Invented two.', 'p2')]),
  );
  const at = (text: string) => html.indexOf(text);
  assert.equal(count(html, 'class="part"'), 3);
  assert.ok(at('Invented part 1?') < at('Invented one.'));
  assert.ok(at('Invented one.') < at('Invented part 2?'));
  assert.ok(at('Invented part 2?') < at('Invented two.'));
  assert.ok(at('Invented two.') < at('Invented part 3?'));
  assert.ok(at('Invented part 3?') < at('Invented three.'));
});

// #137, D-70: the mantra line above the answer. Invented syllables, with accent marks and one
// private-use glyph (#237), shown exactly as sent.
const MANTRA_TEXT = 'कखग॑ चछज॒\u{F11E}\nटठड॑';
const MANTRA_EVENT = {
  event: 'mantra',
  data: { mantras: [{ mantra_id: 'rig/1/2/3', display: 'Invented Veda 1.2.3', text: MANTRA_TEXT }] },
} as const satisfies StreamEvent;

test('the mantra line comes first, above the progress lines, tagged sa, exactly as sent', () => {
  const events = recordedStream('answer');
  const html = card(foldEvents([MANTRA_EVENT, ...events.slice(0, 2)]));
  assert.match(
    html,
    /^<div class="answer"[^>]*><section class="mantra-line" aria-label="The mantra"><figure><figcaption>Invented Veda 1\.2\.3<\/figcaption><p lang="sa">/,
    'first in the card, while the answer is still on its way',
  );
  assert.ok(html.includes(`<p lang="sa">${MANTRA_TEXT}</p>`), 'the text untouched: accents, the glyph, the line break');
  assert.ok(html.indexOf('class="mantra-line"') < html.indexOf('class="progress"'));
});

test('the mantra line stays above a finished answer, and its label is in the page language', () => {
  const finished = card(foldEvents([MANTRA_EVENT, ...recordedStream('answer')]));
  assert.ok(finished.indexOf('class="mantra-line"') < finished.indexOf('class="sentence"'));
  assert.match(finished, /<h2>References<\/h2>/, 'the references are drawn too: a mantra may be both');
  const hindi = card(foldEvents([MANTRA_EVENT, ...recordedStream('answer')]), { lang: 'hi' });
  assert.match(hindi, /<section class="mantra-line" aria-label="मन्त्र">/);
  assert.doesNotMatch(card(foldEvents(recordedStream('answer'))), /mantra-line/, 'no event, no line');
});

test('a tag in a mantra line or its reference shows as text and never runs', () => {
  const tag = '<script>alert("invented")</script>';
  const html = card(
    foldEvents([
      {
        event: 'mantra',
        data: { mantras: [{ mantra_id: 'rig/1/2/3', display: `Invented Veda ${tag}`, text: `कखग ${tag}` }] },
      },
    ]),
  );
  assert.doesNotMatch(html, /<script/);
  assert.equal(count(html, '&lt;script&gt;alert(&quot;invented&quot;)&lt;/script&gt;'), 2);
});

// ---- X8.4 (D-79): every statement in full, then the summary under the last one ----

function summaryStream(name = 'answer', options: SummaryOptions = {}): StreamEvent[] {
  return withSummary(STREAMS.get(name) ?? [], options).map((event) => {
    const parsed = toStreamEvent(event.event, JSON.stringify(event.data));
    assert.ok(parsed !== null);
    return parsed;
  });
}

test('with a summary, every statement shows in full and the summary stands directly under the last one', () => {
  const html = card(foldEvents(summaryStream()));
  assert.doesNotMatch(html, /class="fold|class="statements"|class="chevron"|Who said what/, 'no fold, no arrow, no button');
  assert.equal(count(html, 'class="sentence"'), 2, 'every statement, each with its marker');
  assert.match(html, /river wakes\.<button[^>]*class="marker"[^>]*>\[2\]<\/button>/);
  assert.match(html, /<\/p><\/div><\/div><\/div><section class="summary"><h2>Summary<\/h2><p class="summary-text" lang="en"><span>In short, both invented teachers/, 'the body ends, the summary begins');
  assert.match(html, /<p class="summary-note">This sums up the checked statements above\. Each statement carries its reference\.<\/p><\/section>/);
  assert.ok(html.indexOf('class="summary"') < html.indexOf('class="references"'));
  assert.ok(html.indexOf('class="summary"') < html.indexOf('class="related"'), 'above the related mantras');
  assert.ok(html.indexOf('class="summary"') < html.indexOf(REPORT), 'above the report link');
  assert.ok(html.includes(DETAILED));
});

test('the summary heading and its note speak the page language, the summary its own', () => {
  const html = card(foldEvents(summaryStream()), { lang: 'hi' });
  assert.match(html, /<section class="summary"><h2>सार<\/h2><p class="summary-text" lang="en">/);
  assert.match(html, /<p class="summary-note">यह ऊपर दिए गए जाँचे हुए कथनों का सार है।/);
});

test('a deep answer with a summary keeps its part headings, and the summary comes after the last part', () => {
  const html = card(foldEvents(summaryStream('deep')));
  assert.equal(count(html, 'class="part"'), 2);
  assert.ok(html.indexOf('class="part"') < html.indexOf('class="sentence"'));
  assert.ok(html.lastIndexOf('class="sentence"') < html.indexOf('class="summary"'));
  assert.doesNotMatch(html, /class="fold/);
});

test('with no summary, nothing stands under the statements: no heading, no note', () => {
  for (const name of STREAMS.keys()) {
    const html = shown(name);
    assert.doesNotMatch(html, /class="summary|summary-note|class="statements"|class="fold"|<h2>Summary<\/h2>/, name);
  }
});

test('with no plan, while the summary is written, the statements show and a live line under them says so', () => {
  const events = summaryStream('answer', { planned: false });
  const started = events.findIndex((event) => event.event === 'stage' && event.data.stage === 'summary');
  const html = card(foldEvents(events.slice(0, started + 1)));
  assert.equal(count(html, 'class="sentence"'), 2);
  assert.match(html, /<p class="live" aria-hidden="true"><span class="spinner"><\/span>Summing up the answer<\/p>/);
  assert.ok(html.lastIndexOf('class="sentence"') < html.indexOf('class="live"'));
});

// ---- X8.3: words one after another, and live progress ----

test('with the reveal on, the first draw shows no word yet, and nothing below the answer', () => {
  const html = card(foldEvents(recordedStream('answer')), { reveal: true });
  assert.doesNotMatch(html, /class="sentence"/, 'the words come in one after another after the first draw');
  assert.match(html, /class="progress"/, 'the progress lines stay until the first word, so the card is never empty');
  assert.match(html, /<span class="progress-bar" aria-hidden="true"><\/span>/);
  assert.match(html, /<div class="answer" aria-busy="true">/);
  assert.ok(!html.includes(DETAILED) && !html.includes(REPORT), 'the buttons wait for the last word');
  assert.doesNotMatch(html, /Related mantras/);
  assert.match(html, /<p class="visually-hidden" role="status"><\/p>/, 'nothing is announced yet');
});

test('with the reveal on, the statements are typed first and the summary waits for its turn', () => {
  const html = card(foldEvents(summaryStream()), { reveal: true });
  assert.doesNotMatch(html, /class="sentence"/, 'the statements come in word by word after the first draw');
  assert.doesNotMatch(html, /class="summary/, 'the summary is typed after the last statement (reveal.test.ts walks the cursor)');
  assert.match(html, /class="progress"/, 'the progress lines stay until the first word');
});

test('a finished answer is announced once: that it is ready, and its summary or fixed reply', () => {
  const plain = card(foldEvents(recordedStream('answer')));
  assert.match(plain, /<div class="answer" aria-busy="false">/);
  assert.match(plain, /<p class="visually-hidden" role="status">The answer is ready\.<\/p>/);
  assert.doesNotMatch(plain, /aria-live/, 'the card is no live region, so words are not read one by one');
  const summed = card(foldEvents(summaryStream()));
  assert.match(summed, /role="status">The answer is ready\.<span lang="en"> In short, both invented teachers/);
  const declined = card(foldEvents(recordedStream('not_found')));
  assert.match(declined, /role="status">The answer is ready\.<span[^>]*> This invented reply stands in for the fixed not-found text\./);
  const hindi = card(foldEvents(recordedStream('answer')), { lang: 'hi' });
  assert.match(hindi, /role="status">उत्तर तैयार है।<\/p>/);
  assert.match(card(foldEvents(recordedStream('answer').slice(0, 8))), /role="status"><\/p>/, 'not while it works');
});

test('while the visitor waits, each stage shows as done or running, from the first moment', () => {
  const html = shown('answer', 5);
  assert.match(html, /<li class="finished"><span class="tick" aria-hidden="true"><\/span>Understanding the question<\/li>/);
  assert.match(html, /<li class="current"><span class="spinner" aria-hidden="true"><\/span>/);
  const first = card(foldEvents([]));
  assert.match(first, /<li class="current"><span class="spinner" aria-hidden="true"><\/span>Sending your question<\/li>/);
});

test('the page starts with what it does, in three lines, in its own language', () => {
  const html = render.renderApp();
  assert.match(html, /<section class="welcome" aria-labelledby="welcome-title"><h2 id="welcome-title">How it works<\/h2><ol><li>/);
  assert.equal(count(html, '<li>'), 3);
  assert.match(html, /<span class="emblem" aria-hidden="true"><svg/);
});

// ---- summary_planned: the statements show as they come, and the wait stands under them ----

function at(events: StreamEvent[], kind: string, stage?: string): StreamEvent[] {
  const index = events.findIndex((event) => event.event === kind && (stage === undefined || (event.event === 'stage' && event.data.stage === stage)));
  assert.ok(index !== -1);
  return events.slice(0, index + 1);
}

test('with a plan, the first statement shows at once, and the wait for the summary stands under it', () => {
  const html = card(foldEvents(at(summaryStream(), 'sentence')));
  assert.match(html, /<div class="body"[^>]*><div><div class="block"><p class="sentence">An invented commentator says the lamp is lit at dawn\./);
  assert.match(html, /<\/div><\/div><\/div><div class="summary-pending"><span class="spinner" aria-hidden="true"><\/span><div class="pending-words"><p class="pending-title">Writing<\/p><\/div><\/div>/, 'directly under the statements, never on top');
  assert.doesNotMatch(html, /pending-time/, 'no summary clock before every statement is in');
  assert.doesNotMatch(html, /class="fold|class="live"|class="progress"/, 'one line says what runs');
});

test('with a plan and the reveal on, the first statement is typed: the progress lines stay until its first word', () => {
  const html = card(foldEvents(at(summaryStream(), 'sentence')), { reveal: true });
  assert.match(html, /class="progress"/);
  assert.doesNotMatch(html, /summary-pending|class="sentence"/, 'nothing under an empty card');
});

test('while the planned summary is written, the wait under the statements says the answer above is ready', () => {
  const html = card(foldEvents(at(summaryStream(), 'stage', 'summary')));
  assert.equal(count(html, 'class="sentence"'), 2, 'every statement shows; the wait hides none');
  assert.ok(html.lastIndexOf('class="sentence"') < html.indexOf('class="summary-pending"'));
  assert.ok(html.indexOf('class="summary-pending"') < html.indexOf('class="references"'), 'where the summary will stand');
  assert.match(html, /<p class="pending-title">The answer is ready\. Its summary is being written\.<\/p><p class="pending-hint">You can read the statements above while you wait\.<\/p>/);
  assert.match(html, /<p class="pending-hint">[^<]*<\/p><div class="pending-time" aria-hidden="true"><span class="progress-bar"><\/span><\/div>/, 'a moving bar; the seconds from 3 on');
  const hindi = card(foldEvents(at(summaryStream(), 'stage', 'summary')), { lang: 'hi' });
  assert.match(hindi, /<p class="pending-title">उत्तर तैयार है। उसका सार लिखा जा रहा है।<\/p><p class="pending-hint">प्रतीक्षा करते हुए आप ऊपर दिए कथन पढ़ सकते हैं।<\/p>/);
});

test("between the server's last stage and the summary stage, the wait never falls back to a bare Working", () => {
  const stream = summaryStream();
  const writeDone = stream.findIndex((event) => event.event === 'stage' && event.data.stage === 'write' && event.data.status === 'done');
  const between = card(foldEvents(stream.slice(0, writeDone + 1)));
  assert.match(between, /<p class="pending-title">Writing<\/p><\/div>/, 'the last stage stays while none runs');
  assert.doesNotMatch(between, /pending-time/);
  const references = card(foldEvents(at(stream, 'references')));
  assert.match(references, /<p class="pending-title">The answer is ready\. Its summary is being written\.<\/p>/, 'every statement is in once the references came');
  assert.match(references, /class="pending-time"/);
  assert.doesNotMatch(references, /class="related"/, 'related mantras come after the summary, never before it and again after');
  const whole = card(foldEvents(stream));
  assert.match(whole, /class="related"/);
});

test('when the planned summary comes, it takes the place of the wait, under the statements', () => {
  const html = card(foldEvents(at(summaryStream(), 'summary')));
  assert.doesNotMatch(html, /summary-pending|class="live"/, 'nothing between the statements and the summary while done is on its way');
  assert.equal(count(html, 'class="sentence"'), 2);
  assert.match(html, /<\/div><\/div><\/div><section class="summary"><h2>Summary<\/h2><p class="summary-text"><span>In short/, 'no language until done');
  assert.ok(html.indexOf('class="summary"') < html.indexOf('class="references"'));
});

test('when done comes with no summary, the wait goes and nothing stands in its place', () => {
  const late = summaryStream('answer', { texts: [] });
  const whole = card(foldEvents(late));
  assert.doesNotMatch(whole, /summary-pending|class="summary|<h2>Summary<\/h2>|class="fold/);
  assert.equal(count(whole, 'class="sentence"'), 2);
  assert.ok(whole.includes(DETAILED), 'and it ends as any answer');
  assert.doesNotMatch(card(foldEvents(late), { reveal: true }), /class="sentence"/, 'typed from the first word, as before');
});
