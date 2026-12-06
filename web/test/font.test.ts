// The font the page serves for Devanagari and the Vedic signs (#237, D-72): Noto Sans Devanagari,
// under the SIL Open Font License. It must hold every sign the stored mantra text uses and every
// standard character D-72's map puts in place of a private-use one, so the page draws them on a
// device whose own fonts lack them. Read from the font file itself, with no package.

import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { test } from 'node:test';

const CSS = readFileSync(new URL('../src/app.css', import.meta.url), 'utf-8');
const THEME = readFileSync(new URL('../src/theme.css', import.meta.url), 'utf-8');
const FONT = new URL('../src/fonts/NotoSansDevanagari-wght.ttf', import.meta.url);
const LICENCE = new URL('../public/fonts/NotoSansDevanagari-OFL.txt', import.meta.url);

/** The code points a TrueType font maps, from its cmap table (formats 4 and 12). */
function mapped(bytes: Buffer): Set<number> {
  const tables = bytes.readUInt16BE(4);
  let base = -1;
  for (let i = 0; i < tables; i += 1) {
    if (bytes.toString('latin1', 12 + 16 * i, 16 + 16 * i) === 'cmap') base = bytes.readUInt32BE(20 + 16 * i);
  }
  assert.ok(base >= 0, 'the font has a cmap table');
  const points = new Set<number>();
  const count = bytes.readUInt16BE(base + 2);
  for (let i = 0; i < count; i += 1) {
    const at = base + bytes.readUInt32BE(base + 8 + 8 * i);
    const format = bytes.readUInt16BE(at);
    if (format === 4) {
      const segments = bytes.readUInt16BE(at + 6) / 2;
      for (let s = 0; s < segments; s += 1) {
        const end = bytes.readUInt16BE(at + 14 + 2 * s);
        const start = bytes.readUInt16BE(at + 16 + 2 * segments + 2 * s);
        if (start !== 0xffff) for (let c = start; c <= end; c += 1) points.add(c);
      }
    } else if (format === 12) {
      const groups = bytes.readUInt32BE(at + 12);
      for (let g = 0; g < groups; g += 1) {
        const start = bytes.readUInt32BE(at + 16 + 12 * g);
        const end = bytes.readUInt32BE(at + 20 + 12 * g);
        for (let c = start; c <= end; c += 1) points.add(c);
      }
    }
  }
  return points;
}

test('the page serves its Devanagari font for Devanagari and the Vedic signs only, first in its list', () => {
  assert.match(CSS, /@font-face \{\s*font-family: 'Vedic Devanagari';\s*src: url\('\.\/fonts\/NotoSansDevanagari-wght\.ttf'\) format\('truetype'\);/);
  assert.match(CSS, /unicode-range: U\+0900-097F, U\+1CD0-1CFF, U\+A8E0-A8FF, U\+200C-200D, U\+25CC;/);
  assert.match(CSS, /font-display: swap;/);
  // Every font stack of the theme (X8.1) puts the served font first, and the page takes one.
  const stacks = [...THEME.matchAll(/(--font-[\w-]+):\s*([^;]+);/g)];
  assert.ok(stacks.length >= 2);
  for (const [, name, stack] of stacks) {
    assert.match(stack ?? '', /^'Vedic Devanagari', /, name);
  }
  assert.match(CSS, /:root \{[^}]*font-family: var\(--font-ui\);/);
});

test('the font file is a TrueType font under 400 KB, with its licence beside the page', () => {
  assert.ok(existsSync(FONT));
  const bytes = readFileSync(FONT);
  assert.ok(bytes.length < 400_000, `${bytes.length} bytes`);
  assert.equal(bytes.readUInt32BE(0), 0x00010000, 'a TrueType font');
  const licence = readFileSync(LICENCE, 'utf-8');
  assert.match(licence, /SIL OPEN FONT LICENSE Version 1\.1/);
  assert.match(licence, /The Noto Project Authors/);
});

test('the font holds every sign the stored text uses and every character of D-72’s map', () => {
  const points = mapped(readFileSync(FONT));
  const need = [
    // signs the stored accented and plain texts use (X's count of 3 Dec)
    0x0901, 0x0902, 0x0903, 0x093c, 0x093d, 0x0951, 0x0952, 0x1cd5,
    0xa8e1, 0xa8e2, 0xa8e3, 0xa8eb, 0xa8ec, 0xa8ef, 0xa8f1, 0xa8f3,
    // D-72's map (#237): the standard characters that replace the private-use ones
    0x090b, 0x0926, 0x092a, 0x0936, 0x0944, 0x094d, 0x0960, 0x0967, 0x0969, 0x096b,
    0x1cd6, 0x1ce1, 0x1ce9, 0x1cea, 0x1ceb, 0x1cec, 0x1cf2,
    // joiners and the dotted circle that shaping may need
    0x200c, 0x200d, 0x25cc,
  ];
  const missing = need.filter((c) => !points.has(c)).map((c) => `U+${c.toString(16).toUpperCase()}`);
  assert.deepEqual(missing, []);
  for (let c = 0x0900; c <= 0x097f; c += 1) assert.ok(points.has(c), `U+${c.toString(16).toUpperCase()}`);
  for (let c = 0xa8e0; c <= 0xa8ff; c += 1) assert.ok(points.has(c), `U+${c.toString(16).toUpperCase()}`);
});
