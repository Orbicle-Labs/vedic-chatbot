// X8.3: words appear one after another. The arithmetic of the reveal, with Node alone.

import assert from 'node:assert/strict';
import { test } from 'node:test';

import { REVEAL_EASY_BACKLOG, REVEAL_TICK_MS, firstWords, revealStep, statementsThenSummary, wordCount, wordsShown } from '../src/stream/reveal.ts';

test('words are counted between spaces, in Devanagari as in English', () => {
  assert.equal(wordCount('An invented lamp burns.'), 4);
  assert.equal(wordCount('  two   words \n'), 2);
  assert.equal(wordCount(''), 0);
  assert.equal(wordCount('   '), 0);
  assert.equal(wordCount('कखग घङच छजझ'), 3);
});

test('the first words of a text keep its own spacing and end on a word', () => {
  const text = 'An invented  lamp\nburns at dawn.';
  assert.equal(firstWords(text, 0), '');
  assert.equal(firstWords(text, 1), 'An');
  assert.equal(firstWords(text, 3), 'An invented  lamp');
  assert.equal(firstWords(text, 4), 'An invented  lamp\nburns');
  assert.equal(firstWords(text, 6), text);
  assert.equal(firstWords(text, 99), text);
});

test('a word with its marks stays whole: accents and the Vedic signs are never cut off', () => {
  const word = 'क॑खग॒'; // invented letters with an udatta and an anudatta
  assert.equal(firstWords(`${word} घङ`, 1), word);
});

test('the revealed words fill the texts in reading order', () => {
  assert.deepEqual(wordsShown([3, 2, 4], 0), [0, 0, 0]);
  assert.deepEqual(wordsShown([3, 2, 4], 4), [3, 1, 0]);
  assert.deepEqual(wordsShown([3, 2, 4], 9), [3, 2, 4]);
  assert.deepEqual(wordsShown([3, 2, 4], 50), [3, 2, 4]);
  assert.deepEqual(wordsShown([], 5), []);
});

test('one word a step while little waits, more when much waits', () => {
  assert.equal(revealStep(1), 1);
  assert.equal(revealStep(REVEAL_EASY_BACKLOG), 1);
  assert.equal(revealStep(REVEAL_EASY_BACKLOG + 1), 2);
  assert.equal(revealStep(600), 10);
});

function secondsToShow(words: number): number {
  let shown = 0;
  let steps = 0;
  while (shown < words) {
    shown += revealStep(words - shown);
    steps += 1;
  }
  return (steps * REVEAL_TICK_MS) / 1000;
}

test('a short answer reads as it grows, and a whole deep answer shows within seconds', () => {
  const sentence = secondsToShow(20);
  assert.ok(sentence >= 0.4 && sentence <= 1, `20 words in ${sentence} s`);
  const deep = secondsToShow(800);
  assert.ok(deep <= 8, `800 words in ${deep} s`);
  assert.ok(secondsToShow(150) <= 4, '150 words');
});

test('one cursor types the statements first, then the summary under them (X8.4)', () => {
  const statements = [3, 2];
  const summary = [4, 1];
  assert.deepEqual(statementsThenSummary(statements, summary, 0), { statements: [0, 0], summary: null });
  assert.deepEqual(statementsThenSummary(statements, summary, 4), { statements: [3, 1], summary: null }, 'the summary waits its turn');
  assert.deepEqual(statementsThenSummary(statements, summary, 5), { statements: [3, 2], summary: [0, 0] }, 'heading and caret, no word yet');
  assert.deepEqual(statementsThenSummary(statements, summary, 7), { statements: [3, 2], summary: [2, 0] });
  assert.deepEqual(statementsThenSummary(statements, summary, Number.POSITIVE_INFINITY), { statements: [3, 2], summary: [4, 1] });
  // While the summary is awaited the run is the statements alone; when it comes, the cursor goes on.
  assert.deepEqual(statementsThenSummary(statements, [], 5), { statements: [3, 2], summary: [] });
  assert.deepEqual(statementsThenSummary(statements, summary, 5).statements, [3, 2], 'no statement is typed again');
});
