import assert from 'node:assert/strict';
import type { AddressInfo } from 'node:net';
import { after, before, test } from 'node:test';

import { approveItem, getItem, getNumbers, listItems, retireItem } from '../src/admin/api.ts';
import { actionsFor, canSubmit, itemToView, numberedPassages, summarise } from '../src/admin/review.ts';
import { adminKeys, at, code } from '../src/admin/texts.ts';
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
  assert.equal(approved.data.history.at(-1)?.note, 'An invented note.');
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

test('a code the API sends is shown by its name, and an unknown code as it came', () => {
  assert.equal(code('wrong', 'hi'), 'गलत');
  assert.equal(code('declined', 'en'), 'declined');
  assert.equal(code('something_new', 'hi'), 'something_new');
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
