import assert from 'node:assert/strict';
import { test } from 'node:test';

import { keysOf, langTag, stageText, startLanguage, t } from '../src/strings.ts';

test('a language code from the API becomes a lang value only when it is a well-formed tag', () => {
  assert.equal(langTag('hi'), 'hi');
  assert.equal(langTag('en'), 'en');
  assert.equal(langTag('hi-Latn'), 'hi-Latn');
  assert.equal(langTag(null), undefined);
  assert.equal(langTag(undefined), undefined);
  assert.equal(langTag(''), undefined);
  assert.equal(langTag('hi latn'), undefined);
  assert.equal(langTag('"><b'), undefined);
});

test('English and Hindi have exactly the same keys', () => {
  assert.deepEqual([...keysOf('hi')].sort(), [...keysOf('en')].sort());
});

test('each Hindi text keeps the placeholders of its English text', () => {
  const places = (text: string) => [...text.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();
  for (const key of keysOf('en')) {
    assert.deepEqual(places(t(key, {}, 'hi')), places(t(key, {}, 'en')), key);
  }
});

test('the Hindi texts are written in Devanagari, apart from their placeholders', () => {
  for (const key of keysOf('hi')) {
    const text = t(key, {}, 'hi').replace(/\{\w+\}/g, '');
    assert.doesNotMatch(text, /[A-Za-z]/, key);
    assert.match(text, /[ऀ-ॿ]/, key);
  }
});

test('a stage line and its count in Hindi', () => {
  assert.equal(stageText({ stage: 'read', messageKey: 'stage.read', status: 'done', count: 42 }, 'hi'), '42 भाष्य पढ़े गए');
});

test('the start language: a saved choice first, then the browser, then English', () => {
  assert.equal(startLanguage('hi', ['en-US']), 'hi');
  assert.equal(startLanguage(null, ['hi-IN', 'en']), 'hi');
  assert.equal(startLanguage(null, ['en-IN', 'hi']), 'en');
  assert.equal(startLanguage(null, ['mr-IN', 'hi']), 'hi');
  assert.equal(startLanguage('fr', ['de-DE']), 'en');
  assert.equal(startLanguage(null, []), 'en');
});

test('a stage line shows its count once the stage is done', () => {
  assert.equal(stageText({ stage: 'search', messageKey: 'stage.search', status: 'start', count: null }), 'Searching the library');
  assert.equal(stageText({ stage: 'search', messageKey: 'stage.search', status: 'done', count: 227 }), 'Found 227 passages');
});

test('a done stage with no count or no counted text keeps its plain line', () => {
  assert.equal(stageText({ stage: 'write', messageKey: 'stage.write', status: 'done', count: 6 }), 'Writing');
  assert.equal(stageText({ stage: 'understand', messageKey: 'stage.understand', status: 'done', count: null }), 'Understanding the question');
});

test('a stage the page does not know gets a neutral line, never its raw key', () => {
  assert.equal(stageText({ stage: 'new', messageKey: 'stage.new', status: 'start', count: null }), 'Working');
  assert.equal(stageText({ stage: 'select', messageKey: null, status: 'start', count: null }), 'Choosing the passages');
});

test('every message key the API sends has a text', () => {
  for (const key of [
    'error.generic',
    'mode.off',
    'limits.address_minute',
    'limits.address_day',
    'limits.session_minute',
    'report.failed',
  ]) {
    assert.notEqual(t(key), key, key);
  }
});

test('an unknown key shows the generic error text', () => {
  assert.equal(t('nothing.here'), t('error.generic'));
});

test('values fill their places, and a missing value leaves its place visible', () => {
  assert.equal(t('ui.more', { count: 37 }), 'and 37 more');
  assert.equal(t('ui.more'), 'and {count} more');
});
