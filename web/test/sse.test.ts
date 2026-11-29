import assert from 'node:assert/strict';
import { test } from 'node:test';

import { createSseParser } from '../src/stream/sse.ts';

test('a message is complete only at the blank line', () => {
  const parser = createSseParser();
  assert.deepEqual(parser.push('event: stage\ndata: {"a":1}\n'), []);
  assert.deepEqual(parser.push('\n'), [{ event: 'stage', data: '{"a":1}' }]);
});

test('a message split anywhere across chunks comes out whole', () => {
  const text = 'event: sentence\ndata: {"text":"An invented line."}\n\nevent: done\ndata: {}\n\n';
  for (let cut = 1; cut < text.length; cut += 1) {
    const parser = createSseParser();
    const out = [...parser.push(text.slice(0, cut)), ...parser.push(text.slice(cut))];
    assert.deepEqual(
      out,
      [
        { event: 'sentence', data: '{"text":"An invented line."}' },
        { event: 'done', data: '{}' },
      ],
      `cut at ${cut}`,
    );
  }
});

test('CRLF and CR line ends are read like LF, also when CRLF is split', () => {
  const parser = createSseParser();
  const out = [
    ...parser.push('event: a\r'),
    ...parser.push('\ndata: 1\r\n\r'),
    ...parser.push('\nevent: b\rdata: 2\r\r'),
    ...parser.push('x'),
  ];
  assert.deepEqual(out, [
    { event: 'a', data: '1' },
    { event: 'b', data: '2' },
  ]);
});

test('several data lines join with a newline, and comments are skipped', () => {
  const parser = createSseParser();
  const out = parser.push(': keep-alive\nevent: x\ndata: one\ndata:two\n\n');
  assert.deepEqual(out, [{ event: 'x', data: 'one\ntwo' }]);
});

test('a message without data is not sent, and one without a name is a "message"', () => {
  const parser = createSseParser();
  assert.deepEqual(parser.push('event: empty\n\ndata: plain\n\n'), [{ event: 'message', data: 'plain' }]);
});

test('text in Devanagari and other scripts passes through unchanged', () => {
  const parser = createSseParser();
  const data = '{"text":"एक कल्पित वाक्य।"}';
  assert.deepEqual(parser.push(`event: sentence\ndata: ${data}\n\n`), [{ event: 'sentence', data }]);
});
