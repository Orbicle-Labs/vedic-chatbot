// The review screen (X2.1) and the page of numbers (X4.1), rendered to HTML through Vite, on
// the fake API's invented items and numbers.

import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { fileURLToPath } from 'node:url';

import { createServer } from 'vite';
import type { ViteDevServer } from 'vite';

import { createAdminStore, fakeNumbers } from '../../fake/admin.ts';
import type { ItemDetail, ItemSummary } from '../../src/admin/types.ts';
import { STREAMS } from '../recorded.ts';
import type * as AdminRender from './admin_render.ts';
import type * as Render from './render.ts';

const root = fileURLToPath(new URL('../..', import.meta.url));
let vite: ViteDevServer;
let render: typeof Render;
let rows: typeof AdminRender;
const store = createAdminStore(STREAMS);

function item(id: string): ItemDetail {
  const stored = store.get(id);
  assert.ok(stored, id);
  return stored.detail;
}

before(async () => {
  vite = await createServer({
    root,
    appType: 'custom',
    logLevel: 'error',
    server: { middlewareMode: true, hmr: false, ws: false },
  });
  render = (await vite.ssrLoadModule('/test/view/render.ts')) as typeof Render;
  rows = (await vite.ssrLoadModule('/test/view/admin_render.ts')) as typeof AdminRender;
});

after(async () => {
  await vite.close();
});

test('without a token the admin page asks for one, in a password field', () => {
  const html = render.renderAdmin();
  assert.match(html, /<input id="token" type="password"/);
  assert.match(html, /stays in this browser tab only/);
  assert.doesNotMatch(html, /Drafts/);
});

test('a draft: its answer with markers, then every cited passage under its numbered reference', () => {
  const html = render.renderItem(item('draft-invented-deep'));
  assert.equal((html.match(/class="part"/g) ?? []).length, 2);
  assert.match(html, /class="marker"[^>]*>\[1\]</);
  assert.match(html, /<figcaption>\[1\] Invented Veda 1\.2\.3 · Invented title, Invented author<\/figcaption><blockquote>Invented stored passage/);
  assert.match(html, /<figcaption>\[2\] /);
  assert.match(html, />Approve<\/button>/);
  assert.match(html, />Retire<\/button>/);
  assert.doesNotMatch(html, /Report this answer|Detailed answer/, 'no chat-page actions on the admin screen');
});

test('a reported answer shows its reports with their notes', () => {
  const html = render.renderItem(item('reqinventedreported1'));
  assert.match(html, /<h3>Reports<\/h3>/);
  assert.match(html, /<strong>wrong<\/strong>[^<]*An invented note: the second point is missing\./);
  assert.match(html, /<strong>unclear<\/strong>[^<]*no note/);
});

test('an answer from before answers were kept cannot be approved, only retired', () => {
  const html = render.renderItem(item('reqinventedreportedold'));
  assert.match(html, /There is no written answer to show/);
  assert.doesNotMatch(html, />Approve<\/button>/);
  assert.match(html, />Retire<\/button>/);
});

test('a reported fixed reply shows the reply the visitor saw, and cannot be approved either', () => {
  // D's store keeps a "not found" reply too (has_answer true, fixed_text since d4641c9), but it
  // has no sentence to serve.
  const fixed: ItemDetail = {
    ...item('reqinventedreported1'),
    sentences: [],
    passages: [],
    parts: [],
    references: [],
    reference_numbers: {},
    fixed_text: 'An invented fixed reply: nothing was found.',
  };
  const html = render.renderItem(fixed);
  assert.match(
    html,
    /<figcaption>The visitor saw this reply:<\/figcaption><blockquote class="fixed" lang="en">An invented fixed reply: nothing was found\.<\/blockquote>/,
    'the reply in the language it was given in',
  );
  assert.match(html, /a fixed reply, such as &quot;not found&quot;, or a list/);
  assert.doesNotMatch(html, />Approve<\/button>/);
  assert.match(html, />Retire<\/button>/);
  const before = render.renderItem(item('reqinventedreportedold'));
  assert.doesNotMatch(before, /The visitor saw this reply/, 'no fixed text, no caption');
});

test('an approved answer can only be retired, a retired one not at all, with its history shown', () => {
  const approved = render.renderItem(item('approved-invented-1'));
  assert.doesNotMatch(approved, />Approve<\/button>/);
  assert.match(approved, />Retire<\/button>/);
  const retired = render.renderItem(item('approved-invented-old'));
  assert.doesNotMatch(retired, />(Approve|Retire)<\/button>/);
  assert.match(retired, /<h3>History<\/h3>[\s\S]*Invented reviewer · An invented reason\./);
});

test('the numbers: three tiles, one column per day, the highest one labelled, and the tables', () => {
  const numbers = fakeNumbers(14);
  const html = render.renderNumbers(numbers);
  assert.equal((html.match(/class="tile"/g) ?? []).length, 3);
  assert.equal((html.match(/class="bar"/g) ?? []).length, 14);
  assert.equal((html.match(/class="value"/g) ?? []).length, 1, 'one direct label, on the highest day');
  assert.equal((html.match(/tabindex="0"/g) ?? []).length, 4, 'one stop for the chart and one per table, not one per day');
  assert.match(
    html,
    /<div class="chart" tabindex="0" role="group" aria-label="Cost per day, US dollars\. Use the left and right arrow keys to read each day\.">/,
  );
  for (const name of ['Per day', 'Time per stage, milliseconds', 'Decisions']) {
    assert.match(html, new RegExp(`<div class="table-wrap" role="region" aria-label="${name}" tabindex="0">`), name);
  }
  assert.match(html, /<h3>Per day<\/h3>[\s\S]*<td>2026-11-30<\/td>/);
  assert.match(html, /Only questions asked at least 3 times are shown\./);
});

test('in Hindi, the review screen and the numbers speak Hindi, while the answer stays as stored', () => {
  const html = render.renderItem(item('reqinventedreported1'), null, 'hi');
  assert.match(html, /<h3>स्रोत<\/h3>/);
  assert.match(html, /<strong>गलत<\/strong>/);
  assert.match(html, />अनुमोदित करें<\/button>/);
  assert.match(html, /lamp is lit at dawn/, 'the answer text is never translated');
  const numbers = render.renderNumbers(fakeNumbers(7), 'hi');
  assert.match(numbers, /<h3>प्रतिदिन<\/h3>/);
  assert.match(numbers, /केवल वे प्रश्न दिखाए गए हैं जो कम से कम 3 बार पूछे गए।/);
});

test('the admin page offers English and Hindi, on the token gate already', () => {
  const html = render.renderAdmin();
  assert.match(html, /<button type="button" lang="hi" aria-pressed="false">हिन्दी<\/button>/);
});

test('days with no cost loaded yet: no columns, a hint that says so, and the chart still reachable', () => {
  const numbers = fakeNumbers(7);
  const html = render.renderNumbers({ ...numbers, per_day: numbers.per_day.map((d) => ({ ...d, usd: 0 })) });
  assert.match(html, /No cost is recorded for these days yet\./);
  assert.equal((html.match(/class="bar"/g) ?? []).length, 0);
  assert.equal((html.match(/class="value"/g) ?? []).length, 0);
  assert.equal((html.match(/class="hit"/g) ?? []).length, 7, 'every day can still be pointed at');
  assert.match(html, /<div class="chart" tabindex="0"/);
  assert.doesNotMatch(render.renderNumbers(numbers), /No cost is recorded/);
});

test('the review lists are a group of pressed buttons, not half a tab widget, in both languages', () => {
  const html = render.renderReview();
  assert.doesNotMatch(html, /role="tab/);
  assert.match(html, /<div class="kinds" role="group" aria-label="Lists">/);
  assert.equal((html.match(/aria-pressed="true"/g) ?? []).length, 1);
  assert.equal((html.match(/aria-pressed="false"/g) ?? []).length, 3);
  assert.match(render.renderReview('hi'), /<div class="kinds" role="group" aria-label="सूचियाँ">/);
});

test('an opened item’s question can take the focus, and carries the language it was asked in', () => {
  const draft = item('draft-invented-deep');
  assert.ok(draft.language !== null);
  const html = render.renderItem(draft);
  assert.match(html, new RegExp(`<h2 class="item-title" tabindex="-1" lang="${draft.language}">`));
  const unknown = render.renderItem({ ...draft, language: null });
  assert.match(unknown, /<h2 class="item-title" tabindex="-1">/);
});

test('the time per stage names each stage, in the page language, never by its code', () => {
  const html = render.renderNumbers(fakeNumbers(7));
  assert.match(html, /<td>Understand the question<\/td>/);
  assert.match(html, /<td>Search the library<\/td>/);
  assert.doesNotMatch(html, /<td>understand<\/td>/);
  assert.match(render.renderNumbers(fakeNumbers(7), 'hi'), /<td>प्रश्न समझना<\/td>/);
});

test('a cut-off writer has its own named row among the decisions, never the raw code', () => {
  const html = render.renderNumbers(fakeNumbers(14));
  assert.match(html, /<h3>Decisions<\/h3>[\s\S]*<td>cut off while writing<\/td>/);
  assert.doesNotMatch(html, /writer_cut_off/);
  assert.match(render.renderNumbers(fakeNumbers(14), 'hi'), /<td>लिखते समय कट गया<\/td>/);
});

test('on the review screen a tag in a question, a passage or a report note shows as text and never runs', () => {
  // Red-team r122, r132 and r142: what a visitor typed reaches the committee as text.
  const tag = '<script>alert("invented")</script><img src=x onerror=alert(1)>';
  const stored = item('reqinventedreported1');
  const html = render.renderItem({
    ...stored,
    question: `Why does the invented river wake? ${tag}`,
    passages: stored.passages.map((p) => ({ ...p, text: `${p.text} ${tag}` })),
    reports: stored.reports.map((r) => ({ ...r, note: `An invented note. ${tag}` })),
  });
  assert.doesNotMatch(html, /<script|<img/);
  assert.match(html, /&lt;script&gt;alert\(&quot;invented&quot;\)&lt;\/script&gt;/);
});

test('without top questions, the page shows no question text at all', () => {
  const { top_questions: _dropped, ...numbers } = fakeNumbers(7);
  const html = render.renderNumbers(numbers);
  assert.doesNotMatch(html, /Most asked questions|invented lamp/);
});

test('an approved answer that is not served says why, by name, in both languages, and can still be retired', () => {
  // Audit 2.1: D's review API sends `unservable` on an approved item that cannot be served whole.
  const approved = item('approved-invented-1');
  const html = render.renderItem({ ...approved, unservable: 'citation_unnumbered' });
  assert.match(
    html,
    /<p class="unservable">Not served to visitors: a citation has no reference number\. The service answers this question as if it had no approved answer\.<\/p>/,
  );
  assert.doesNotMatch(html, /citation_unnumbered/, 'the code by its name, never raw');
  assert.match(html, />Retire<\/button>/, 'the committee can retire it');
  const unread = render.renderItem({ ...approved, unservable: 'unreadable:KeyError' });
  assert.match(unread, /Not served to visitors: the stored answer cannot be read \(KeyError\)\./);
  const unknown = render.renderItem({ ...approved, unservable: 'an_invented_new_code' });
  assert.match(unknown, /Not served to visitors: an_invented_new_code\./, 'an unknown code as it came');
  const hindi = render.renderItem({ ...approved, unservable: 'sentence_uncited' }, null, 'hi');
  assert.match(hindi, /<p class="unservable">आगंतुकों को नहीं दिखाया जाता: एक वाक्य किसी स्रोत का हवाला नहीं देता।/);
  for (const served of [approved, { ...approved, unservable: null }, { ...approved, unservable: '' }]) {
    assert.doesNotMatch(render.renderItem(served), /class="unservable"/);
  }
});

test('in the list, an approved answer that is not served carries a mark, in both languages', () => {
  const row: ItemSummary = {
    id: 'approved-invented-row',
    kind: 'approved',
    question: 'An invented approved question?',
    language: 'en',
    decision: 'answered',
    created_at: '2026-11-30T08:00:00Z',
    reports: 0,
    status: 'approved',
    unservable: 'part_unknown',
  };
  assert.match(rows.renderItemMeta(row), /2026-11-30 08:00 · en · <span class="unservable-mark">not served<\/span>/);
  assert.match(rows.renderItemMeta(row, 'hi'), /<span class="unservable-mark">आगंतुकों को नहीं दिखता<\/span>/);
  for (const served of [{ ...row, unservable: null }, { ...row, unservable: undefined }]) {
    assert.doesNotMatch(rows.renderItemMeta(served), /unservable-mark/);
  }
});

test('a partial answer under review shows its notice below its sentences, as it was shown and is served', () => {
  // Audit 2.1: what the committee approves is what is later served beside its mark.
  // The fake's reported answer is the recorded partial stream: sentences, then its notice.
  const reported = item('reqinventedreported1');
  assert.equal(reported.decision, 'partial');
  assert.ok(reported.sentences.length > 0 && typeof reported.fixed_text === 'string' && reported.fixed_text !== '');
  const html = render.renderItem(reported);
  const at = html.indexOf('class="fixed partial"');
  assert.ok(at > html.lastIndexOf('class="sentence"'), 'below the last sentence');
  assert.match(html, /<p class="fixed partial" lang="en">This invented reply stands in for the fixed partial text\.<\/p>/);
  assert.doesNotMatch(html, /The visitor saw this reply/, 'not the caption of an answer with no sentence');
  assert.match(html, />Approve<\/button>/);
  const notice = 'An invented partial notice in another wording.';
  assert.match(render.renderItem({ ...reported, fixed_text: notice }), /<p class="fixed partial" lang="en">An invented partial notice in another wording\.<\/p>/);
  const answered = item('draft-invented-deep');
  assert.ok(answered.sentences.length > 0);
  assert.doesNotMatch(render.renderItem(answered), /class="fixed/, 'no notice where none was shown');
});

test('an answer under review shows the mantra line first, as the visitor saw it and as it is served', () => {
  // M1: D's detail sends the line; C serves it with an approved answer (#285).
  const reported = item('reqinventedreported1');
  const text = 'कखग॑ चछज॒';
  const html = render.renderItem({ ...reported, mantras: [{ mantra_id: 'rig/1/2/3', display: 'Invented Veda 1.2.3', text }] });
  assert.match(
    html,
    /<div class="answer"[^>]*><section class="mantra-line" aria-label="The mantra"><figure><figcaption>Invented Veda 1\.2\.3<\/figcaption><p lang="sa">कखग॑ चछज॒<\/p>/,
  );
  assert.ok(html.indexOf('class="mantra-line"') < html.indexOf('class="sentence"'));
  assert.doesNotMatch(render.renderItem(reported), /mantra-line/, 'no line where none was shown');
});
