// X1.4: the page works on a screen 360 pixels wide. Without a browser in the tests, this holds
// the stylesheet to the rules that make it so: the side gutter is 16px, and outside the wide-screen
// media query nothing sets a fixed width wider than the 328px left between the gutters.

import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

const CSS = readFileSync(new URL('../src/app.css', import.meta.url), 'utf-8');
const ROOT_PX = 16;
const NARROW_PX = 360 - 2 * 16;

/** The stylesheet without its @media (min-width: ...) blocks, which apply only to wide screens. */
function narrowRules(css: string): string {
  let out = '';
  let i = 0;
  while (i < css.length) {
    const at = css.indexOf('@media (min-width', i);
    if (at === -1) {
      return out + css.slice(i);
    }
    out += css.slice(i, at);
    let depth = 0;
    let j = css.indexOf('{', at);
    for (; j < css.length; j += 1) {
      if (css[j] === '{') depth += 1;
      if (css[j] === '}') {
        depth -= 1;
        if (depth === 0) break;
      }
    }
    i = j + 1;
  }
  return out;
}

function pixels(value: string): number | null {
  const match = /^(-?[\d.]+)(px|rem|em)$/.exec(value.trim());
  if (match === null) return null;
  const n = Number(match[1]);
  return match[2] === 'px' ? n : n * ROOT_PX;
}

test('on a narrow screen no rule sets a fixed width wider than the space between the gutters', () => {
  const rules = narrowRules(CSS);
  const found = [...rules.matchAll(/(?<![-\w])(width|min-width|flex-basis)\s*:\s*([^;]+);/g)];
  assert.ok(found.length > 0);
  for (const [, property, value] of found) {
    const px = pixels(value ?? '');
    if (px !== null) {
      assert.ok(px <= NARROW_PX, `${property}: ${value} is wider than ${NARROW_PX}px`);
    }
  }
});

test('the page keeps a 16px gutter and lets long words break', () => {
  assert.match(CSS, /\.page\s*\{[^}]*padding:\s*0 16px/);
  assert.ok((CSS.match(/overflow-wrap:\s*anywhere/g) ?? []).length >= 2);
});

test('the side panel for references appears only on wide screens', () => {
  const narrow = narrowRules(CSS);
  assert.doesNotMatch(narrow, /grid-template-columns/);
  assert.match(CSS, /@media \(min-width: 60rem\)[\s\S]*grid-template-columns/);
});
