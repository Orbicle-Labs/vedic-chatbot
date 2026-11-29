import assert from 'node:assert/strict';
import { test } from 'node:test';

import { stageText, t } from '../src/strings.ts';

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
