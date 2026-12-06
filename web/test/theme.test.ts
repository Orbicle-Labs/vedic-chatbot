// X8.1: the page's colours live in one place, src/theme.css, and every pair that carries text is
// held to WCAG 2.2 AA: 4.5:1 for text, 3:1 for a control's edge and the focus ring (1.4.11).

import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

const read = (path: string) => readFileSync(new URL(path, import.meta.url), 'utf-8');
const withoutComments = (css: string) => css.replace(/\/\*[\s\S]*?\*\//g, '');
const THEME = withoutComments(read('../src/theme.css'));
const APP = withoutComments(read('../src/app.css'));
const ADMIN = withoutComments(read('../src/admin/admin.css'));

function tokens(css: string): Map<string, string> {
  const found = new Map<string, string>();
  for (const match of css.matchAll(/(--[\w-]+)\s*:\s*(#[0-9a-fA-F]{6})\s*;/g)) {
    found.set(match[1] ?? '', (match[2] ?? '').toLowerCase());
  }
  return found;
}

function luminance(hex: string): number {
  const channels = (hex.slice(1).match(/../g) ?? []).map((pair) => {
    const value = Number.parseInt(pair, 16) / 255;
    return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
  });
  const [r = 0, g = 0, b = 0] = channels;
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function contrast(a: string, b: string): number {
  const [light, dark] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return ((light ?? 0) + 0.05) / ((dark ?? 0) + 0.05);
}

const COLOURS = tokens(THEME);

// [foreground, background, the least ratio]: each pair the stylesheets draw text or an edge with.
const PAIRS: [string, string, number][] = [
  ['--text', '--bg', 4.5],
  ['--text', '--surface', 4.5],
  ['--text', '--surface-soft', 4.5],
  ['--text', '--accent-soft', 4.5],
  ['--muted', '--bg', 4.5],
  ['--muted', '--surface', 4.5],
  ['--muted', '--surface-soft', 4.5],
  ['--muted', '--accent-soft', 4.5],
  ['--accent', '--surface', 4.5],
  ['--accent', '--bg', 4.5],
  ['--accent', '--surface-soft', 4.5],
  ['--accent', '--accent-soft', 4.5],
  ['--accent-strong', '--accent-soft', 4.5],
  ['--on-accent', '--accent', 4.5],
  ['--on-accent', '--accent-strong', 4.5],
  ['--ok', '--surface', 4.5],
  ['--warn', '--surface', 4.5],
  ['--warn', '--surface-soft', 4.5],
  ['--error', '--surface', 4.5],
  ['--error', '--error-soft', 4.5],
  ['--edge', '--surface', 3],
  ['--edge', '--surface-soft', 3],
  ['--focus', '--bg', 3],
  ['--focus', '--surface', 3],
  ['--focus', '--accent-soft', 3],
];

test('the contrast formula gives the known values', () => {
  assert.equal(contrast('#000000', '#ffffff').toFixed(1), '21.0');
  assert.equal(contrast('#777777', '#ffffff').toFixed(2), '4.48');
});

test('every text and edge pair of the theme meets WCAG AA', () => {
  for (const [fore, back, least] of PAIRS) {
    const a = COLOURS.get(fore);
    const b = COLOURS.get(back);
    assert.ok(a !== undefined && b !== undefined, `${fore} and ${back} are tokens of theme.css`);
    const ratio = contrast(a, b);
    assert.ok(ratio >= least, `${fore} on ${back} is ${ratio.toFixed(2)}:1, below ${least}:1`);
  }
});

test('the page is light everywhere: no dark switch, and no colour outside theme.css', () => {
  for (const [name, css] of [
    ['theme.css', THEME],
    ['app.css', APP],
    ['admin.css', ADMIN],
  ] as const) {
    assert.doesNotMatch(css, /prefers-color-scheme/, name);
  }
  for (const [name, css] of [
    ['app.css', APP],
    ['admin.css', ADMIN],
  ] as const) {
    assert.doesNotMatch(css, /#[0-9a-fA-F]{3,8}\b/, `${name} names a colour; it belongs in theme.css`);
    assert.doesNotMatch(css, /\brgba?\(/, `${name} names a colour; it belongs in theme.css`);
  }
  assert.match(THEME, /color-scheme:\s*light/);
});

test('both pages take the theme', () => {
  assert.match(APP, /@import '\.\/theme\.css';/);
  for (const html of [read('../index.html'), read('../admin.html')]) {
    assert.match(html, /<meta name="color-scheme" content="light" \/>/);
    const ground = /<meta name="theme-color" content="(#[0-9a-f]{6})" \/>/.exec(html)?.[1];
    assert.equal(ground, COLOURS.get('--bg'), 'the browser bar takes the page ground');
  }
});

test('both pages name the tab icon, drawn in the accent tokens', () => {
  for (const html of [read('../index.html'), read('../admin.html')]) {
    assert.match(html, /<link rel="icon" href="\/favicon\.svg" type="image\/svg\+xml" \/>/);
  }
  const icon = read('../public/favicon.svg');
  const colours = [...icon.matchAll(/#[0-9a-fA-F]{3,8}\b/g)].map((match) => match[0].toLowerCase());
  assert.deepEqual(new Set(colours), new Set([COLOURS.get('--accent'), COLOURS.get('--on-accent')]));
  assert.doesNotMatch(icon, /<script|\son\w+=|href=/i, 'the icon holds a drawing only');
});
