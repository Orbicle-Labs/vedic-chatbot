import assert from 'node:assert/strict';
import type { AddressInfo } from 'node:net';
import { after, before, test } from 'node:test';

import { approveItem, getItem, getNumbers, listItems, retireItem } from '../src/admin/api.ts';
import { actionsFor, canSubmit, itemToView, notServed, numberedPassages, stepDay, summarise } from '../src/admin/review.ts';
import { adminKeys, at, code, refusalText, stageName, unservableName } from '../src/admin/texts.ts';
import { markers } from '../src/stream/answer.ts';
import { KEY_NETWORK } from '../src/stream/events.ts';
import { FAKE_ADMIN_TOKEN, fakeNumbers } from '../fake/admin.ts';
import { createFakeServer } from '../fake/replay.ts';
import { STREAMS } from './recorded.ts';

const server = createFakeServer({ streams: STREAMS, delayScale: 0 });
let base = '';
const token = FAKE_ADMIN_TOKEN;

before(async () => {
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
  base = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
});

after(async () => {
  await new Promise<void>((resolve) => server.close(() => resolve()));
});

test('without the right token every admin path answers 401 with its key', async () => {
  for (const result of [
    await listItems('wrong', 'draft', null, { base }),
    await getItem('', 'draft-invented-lamp', { base }),
    await getNumbers('wrong', 14, { base }),
  ]) {
    assert.equal(result.ok, false);
    assert.equal(result.ok ? null : result.key, 'admin.unauthorized');
  }
});

test('the token travels only in the Authorization header, never in the URL', async () => {
  const seen: { url: string; auth: string | null }[] = [];
  const fetchFn: typeof fetch = async (url, init) => {
    seen.push({ url: String(url), auth: new Headers(init?.headers).get('Authorization') });
    return fetch(url, init);
  };
  await listItems(token, 'draft', null, { base, fetchFn });
  await getItem(token, 'draft-invented-lamp', { base, fetchFn });
  await getNumbers(token, 7, { base, fetchFn });
  for (const call of seen) {
    assert.ok(!call.url.includes(token), call.url);
    assert.equal(call.auth, `Bearer ${token}`);
  }
});

test('the lists by kind, newest first, with the old reported answer marked as having no answer', async () => {
  const drafts = await listItems(token, 'draft', null, { base });
  assert.ok(drafts.ok);
  assert.deepEqual(
    drafts.data.items.map((i) => i.id),
    ['draft-invented-deep', 'draft-invented-lamp'],
  );
  const reported = await listItems(token, 'reported', null, { base });
  assert.ok(reported.ok);
  assert.deepEqual(
    reported.data.items.map((i) => [i.reports, i.has_answer]),
    [
      [2, true],
      [1, false],
    ],
  );
});

test('one draft comes with its sentences, its references and the passages they cite', async () => {
  const result = await getItem(token, 'draft-invented-deep', { base });
  assert.ok(result.ok);
  const item = result.data;
  assert.equal(item.parts.length, 2);
  const view = itemToView(item);
  assert.equal(view.phase, 'done');
  assert.deepEqual(
    view.sentences.map((s) => markers(s, view.numbers)),
    [[1], [2]],
  );
  assert.deepEqual(
    numberedPassages(item).map((p) => p.number),
    [1, 2],
  );
});

test('approve a draft, then it cannot be approved again, and retire needs a reason', async () => {
  const id = 'draft-invented-lamp';
  const approved = await approveItem(token, id, '  An invented note.  ', { base });
  assert.ok(approved.ok);
  assert.equal(approved.data.status, 'approved');
  assert.equal(approved.data.kind, 'approved', 'a draft becomes an approved answer, as in D’s store');
  assert.equal(approved.data.approved_answer_id, id, 'it keeps its own ID');
  assert.equal(approved.data.history.at(-1)?.note, 'An invented note.');
  const ids = async (kind: 'draft' | 'approved') => {
    const list = await listItems(token, kind, null, { base });
    return list.ok ? list.data.items.map((i) => i.id) : [];
  };
  assert.ok(!(await ids('draft')).includes(id));
  assert.ok((await ids('approved')).includes(id));
  const again = await approveItem(token, id, '', { base });
  assert.equal(again.ok ? null : again.key, 'admin.wrong_status');
  const noReason = await retireItem(token, id, '   ', { base });
  assert.equal(noReason.ok ? null : noReason.key, 'admin.bad_request');
  const retired = await retireItem(token, id, 'An invented reason.', { base });
  assert.ok(retired.ok);
  assert.equal(retired.data.status, 'retired');
});

test('a reported answer from before answers were kept cannot be approved', async () => {
  const result = await approveItem(token, 'reqinventedreportedold', '', { base });
  assert.equal(result.ok ? null : result.key, 'admin.wrong_status');
});

test('an approved reported answer leaves the reported list and is stored as a new approved answer', async () => {
  const id = 'reqinventedreported1';
  const result = await approveItem(token, id, '', { base });
  assert.ok(result.ok);
  assert.equal(result.data.kind, 'reported', 'it keeps its ID and its kind');
  assert.equal(result.data.status, 'approved');
  const newId = result.data.approved_answer_id;
  assert.ok(newId !== null && newId !== id, 'the approved answer has an ID of its own');
  const reported = await listItems(token, 'reported', null, { base });
  assert.ok(reported.ok);
  assert.ok(!reported.data.items.some((i) => i.id === id), 'its reports are handled');
  const approvedList = await listItems(token, 'approved', null, { base });
  assert.ok(approvedList.ok);
  assert.ok(approvedList.data.items.some((i) => i.id === newId));
  const stored = await getItem(token, newId, { base });
  assert.ok(stored.ok);
  assert.deepEqual(stored.data.sentences, result.data.sentences, 'served as it was shown');
});

test('after 10 wrong tokens from one address, even the right token gets admin.too_many', async () => {
  const guarded = createFakeServer({ streams: STREAMS, delayScale: 0 }); // its own, so the others stay open
  await new Promise<void>((resolve) => guarded.listen(0, '127.0.0.1', resolve));
  const at10 = `http://127.0.0.1:${(guarded.address() as AddressInfo).port}`;
  try {
    for (let i = 0; i < 10; i += 1) {
      const miss = await getNumbers('wrong', 7, { base: at10 });
      assert.equal(miss.ok ? null : miss.key, 'admin.unauthorized');
    }
    const blocked = await listItems(token, 'draft', null, { base: at10 });
    assert.equal(blocked.ok ? null : blocked.status, 429);
    assert.equal(blocked.ok ? null : blocked.key, 'admin.too_many');
  } finally {
    await new Promise<void>((resolve) => guarded.close(() => resolve()));
  }
});

test('a refusal without a body still gets the admin key for its status', async () => {
  const bare = (status: number): typeof fetch => async () => new Response('', { status });
  for (const [status, key] of [
    [401, 'admin.unauthorized'],
    [429, 'admin.too_many'],
    [503, 'admin.store_down'],
  ] as const) {
    const result = await getNumbers(token, 7, { base, fetchFn: bare(status) });
    assert.equal(result.ok ? null : result.key, key);
    assert.notEqual(at(key), at('error.generic'), `${key} has a text of its own`);
  }
});

test('an unknown item answers 404, and a lost connection the network key', async () => {
  const missing = await getItem(token, 'no-such-item', { base });
  assert.equal(missing.ok ? null : missing.key, 'admin.not_found');
  const lost = await getItem(token, 'x', { base: 'http://127.0.0.1:9' });
  assert.equal(lost.ok ? null : lost.key, KEY_NETWORK);
});

test('the numbers: one row per day, and only questions asked at least 3 times', async () => {
  const result = await getNumbers(token, 14, { base });
  assert.ok(result.ok);
  assert.equal(result.data.per_day.length, 14);
  assert.equal(result.data.per_day.at(-1)?.date, '2026-11-30');
  const top = result.data.top_questions;
  assert.ok(top);
  assert.ok(top.items.every((q) => q.count >= top.min_count));
  const bad = await getNumbers(token, 91, { base });
  assert.equal(bad.ok ? null : bad.key, 'admin.bad_request');
});

test('what each status allows, and when a note or a reason may be sent', () => {
  assert.deepEqual(actionsFor('draft'), { approve: true, retire: true });
  assert.deepEqual(actionsFor('reported'), { approve: true, retire: true });
  assert.deepEqual(actionsFor('approved'), { approve: false, retire: true });
  assert.deepEqual(actionsFor('retired'), { approve: false, retire: false });
  assert.equal(canSubmit('approve', ''), true);
  assert.equal(canSubmit('retire', '  '), false);
  assert.equal(canSubmit('retire', 'r'.repeat(501)), false);
  assert.equal(canSubmit('retire', 'An invented reason.'), true);
});

test('the admin texts have the same keys and placeholders in English and Hindi, the Hindi in Devanagari', () => {
  assert.deepEqual([...adminKeys('hi')].sort(), [...adminKeys('en')].sort());
  const places = (text: string) => [...text.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();
  for (const key of adminKeys('en')) {
    assert.deepEqual(places(at(key, {}, 'hi')), places(at(key, {}, 'en')), key);
    const hindi = at(key, {}, 'hi').replace(/\{\w+\}/g, '');
    assert.doesNotMatch(hindi, /[A-Za-z]/, key);
  }
});

test('one report reads in the singular, in English and in Hindi', () => {
  assert.equal(at('admin.reports_count', { count: 1 }), '1 report');
  assert.equal(at('admin.reports_count', { count: 2 }), '2 reports');
  assert.equal(at('admin.reports_count', { count: 1 }, 'hi'), '1 शिकायत');
  assert.equal(at('admin.reports_count', { count: 3 }, 'hi'), '3 शिकायतें');
});

test('every stage the pipeline records has a name in English and Hindi, and an unknown stage shows as it came', () => {
  // The stages of session C's pipeline (run.stage in src/vedic/answer), as /v1/ops/numbers names them.
  const stages = ['approved_exact', 'understand', 'approved', 'search', 'select', 'plan', 'read', 'write', 'check', 'gap'];
  for (const stage of stages) {
    assert.notEqual(stageName(stage, 'en'), stage, stage);
    assert.notEqual(stageName(stage, 'hi'), stage, stage);
  }
  assert.equal(stageName('understand'), 'Understand the question');
  assert.equal(stageName('understand', 'hi'), 'प्रश्न समझना');
  assert.equal(stageName('approved'), 'Look up an approved answer', 'not the decision "approved"');
  assert.equal(stageName('a_future_stage', 'hi'), 'a_future_stage');
});

test('a code the API sends is shown by its name, and an unknown code as it came', () => {
  assert.equal(code('wrong', 'hi'), 'गलत');
  assert.equal(code('declined', 'en'), 'declined');
  assert.equal(code('something_new', 'hi'), 'something_new');
  assert.equal(code('writer_cut_off'), 'cut off while writing', 'D 455ab95');
  assert.equal(code('writer_cut_off', 'hi'), 'लिखते समय कट गया');
});

test('the fake numbers keep a cut-off writer out of the declines, as the API does', () => {
  const numbers = fakeNumbers(14);
  const count = (decision: string) => numbers.decisions.find((r) => r.decision === decision)?.count;
  assert.ok((count('writer_cut_off') ?? 0) > 0);
  assert.equal(count('declined'), numbers.per_day.reduce((s, d) => s + d.declined, 0));
  assert.equal(
    (count('writer_cut_off') ?? 0) + (count('other') ?? 0),
    numbers.per_day.reduce((s, d) => s + d.other, 0),
    'a cut-off is one of the day’s "other"',
  );
});

test('the chart’s keys: the arrows move one day, Home and End jump, any other key is left alone', () => {
  assert.equal(stepDay(null, 'ArrowLeft', 14), 13, 'the first arrow lands on the newest day');
  assert.equal(stepDay(null, 'ArrowRight', 14), 13);
  assert.equal(stepDay(5, 'ArrowLeft', 14), 4);
  assert.equal(stepDay(5, 'ArrowRight', 14), 6);
  assert.equal(stepDay(0, 'ArrowLeft', 14), 0, 'no step before the first day');
  assert.equal(stepDay(13, 'ArrowRight', 14), 13, 'no step after the last day');
  assert.equal(stepDay(5, 'Home', 14), 0);
  assert.equal(stepDay(5, 'End', 14), 13);
  assert.equal(stepDay(5, 'Tab', 14), null, 'Tab still leaves the chart');
  assert.equal(stepDay(null, 'ArrowLeft', 0), null);
});

// Audit 2.1: why an approved answer is not served, and the refusal to approve one.
const UNSERVABLE = [
  'decision_unknown',
  'no_sentence',
  'parts_mismatch',
  'part_unknown',
  'sentence_uncited',
  'citation_unnumbered',
  'unreadable',
  'unknown',
];

test('every reason an approved answer is not served has a name in English and Hindi; an unknown one shows as it came', () => {
  for (const reason of UNSERVABLE) {
    assert.notEqual(unservableName(reason, 'en'), reason, reason);
    assert.notEqual(unservableName(reason, 'hi'), reason, reason);
  }
  assert.equal(unservableName('citation_unnumbered'), 'a citation has no reference number');
  assert.equal(unservableName('unreadable:KeyError'), 'the stored answer cannot be read (KeyError)', 'the class as it came');
  assert.equal(unservableName('unreadable:KeyError', 'hi'), 'सहेजा गया उत्तर पढ़ा नहीं जा सकता (KeyError)');
  assert.equal(unservableName('an_invented_new_code', 'hi'), 'an_invented_new_code');
});

test('only an item with a reason is marked as not served', () => {
  assert.equal(notServed({ unservable: 'part_unknown' }), 'part_unknown');
  assert.equal(notServed({ unservable: null }), null);
  assert.equal(notServed({ unservable: '' }), null);
  assert.equal(notServed({}), null, 'an API without the field marks nothing');
});

test('a refused approval of an answer that cannot be served names its reason code, and never free text', async () => {
  // D's 6a02e4c: 409 with {"message_key": "admin.unservable", "reason": <code>}.
  const reply =
    (status: number, body: unknown): typeof fetch =>
    async () =>
      new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
  const refused = await approveItem(token, 'draft-invented-lamp', '', {
    base,
    fetchFn: reply(409, { message_key: 'admin.unservable', reason: 'citation_unnumbered' }),
  });
  assert.deepEqual(refused, { ok: false, key: 'admin.unservable', status: 409, reason: 'citation_unnumbered' });
  const prose = await approveItem(token, 'draft-invented-lamp', '', {
    base,
    fetchFn: reply(409, { message_key: 'admin.unservable', reason: 'An invented sentence, not a code.' }),
  });
  assert.deepEqual(prose, { ok: false, key: 'admin.unservable', status: 409 }, 'free text is dropped');
  const wrong = await approveItem(token, 'draft-invented-lamp', '', {
    base,
    fetchFn: reply(409, { message_key: 'admin.wrong_status' }),
  });
  assert.deepEqual(wrong, { ok: false, key: 'admin.wrong_status', status: 409 }, 'as before');
});

test('the refusal reads with its reason by name, in English and Hindi, and other refusals as before', () => {
  assert.equal(
    refusalText('admin.unservable', 'citation_unnumbered'),
    'This answer cannot be approved: it could not be served to visitors as it is shown here (a citation has no reference number).',
  );
  assert.match(refusalText('admin.unservable', 'sentence_uncited', 'hi'), /\(एक वाक्य किसी स्रोत का हवाला नहीं देता\)।$/);
  assert.match(refusalText('admin.unservable', undefined), /\(the cause is not known\)\.$/, 'no reason sent');
  assert.match(refusalText('admin.unservable', 'an_invented_new_code'), /\(an_invented_new_code\)\.$/);
  for (const reason of UNSERVABLE) {
    assert.doesNotMatch(refusalText('admin.unservable', reason, 'hi'), /\{why\}|[A-Za-z]/, reason);
  }
  assert.equal(refusalText('admin.wrong_status', undefined), at('admin.wrong_status'));
  assert.equal(refusalText('admin.not_found', undefined, 'hi'), at('admin.not_found', {}, 'hi'));
});

test('a partial answer under review keeps its notice in the view, which the card no longer draws; an answer with none has none', async () => {
  const result = await getItem(token, 'draft-invented-deep', { base });
  assert.ok(result.ok);
  assert.equal(itemToView(result.data).fixedText, null);
  const notice = 'An invented partial notice.';
  assert.equal(itemToView({ ...result.data, decision: 'partial', fixed_text: notice }).fixedText, notice);
  const { fixed_text: _none, ...withoutField } = result.data;
  assert.equal(itemToView(withoutField).fixedText, null, 'an API without the field');
});

test('an answer under review keeps the mantra line the visitor saw; an answer from before M1 has none', async () => {
  // D's a9381a3 sends it in the detail; C serves it with an approved answer (#285).
  const result = await getItem(token, 'draft-invented-deep', { base });
  assert.ok(result.ok);
  assert.deepEqual(itemToView(result.data).mantras, [], 'the fake streams carry no mantra line');
  const mantras = [{ mantra_id: 'rig/1/2/3', display: 'Invented Veda 1.2.3', text: 'कखग॑ चछज॒' }];
  assert.deepEqual(itemToView({ ...result.data, mantras }).mantras, mantras);
  const { mantras: _none, ...beforeM1 } = { ...result.data, mantras };
  assert.deepEqual(itemToView(beforeM1).mantras, [], 'an API without the field');
});

test('the sums of the page of numbers', () => {
  const numbers = fakeNumbers(3);
  const sums = summarise(numbers);
  assert.equal(sums.days.length, 3);
  assert.equal(sums.totalQuestions, numbers.per_day.reduce((s, d) => s + d.questions, 0));
  assert.equal(sums.maxUsd, Math.max(...numbers.per_day.map((d) => d.usd)));
  const empty = summarise({ ...numbers, per_day: [] });
  assert.equal(empty.declineShare, null);
  assert.equal(empty.maxUsd, 0);
});
