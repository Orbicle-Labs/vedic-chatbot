// The page's own texts, by key: the API's message keys (stage.*, error.*, limits.*, mode.off)
// and the page's labels (ui.*). English for now; Hindi joins in X1.4 from this same file.
// Fixed replies chosen by code (fixed_text) never come from here: the page shows them as given.

import type { StageLine } from './stream/answer.ts';

type Texts = Record<string, string>;

const EN: Texts = {
  'ui.title': 'Ask the Vedic library',
  'ui.subtitle': 'Answers come only from the commentaries in the library, each with its reference.',
  'ui.placeholder': 'Ask about a mantra, a commentator or a teaching',
  'ui.ask': 'Ask',
  'ui.asking': 'Answering',
  'ui.you': 'You asked',
  'ui.references': 'References',
  'ui.related': 'Related mantras',
  'ui.approved': 'Approved by the review committee',
  'ui.retry': 'Try again',
  'ui.more': 'and {count} more',
  'ui.quote': 'Quoted text',
  'ui.list_total': '{count} mantras in all',
  'ui.chars_left': '{count} characters left',

  // stage lines: the start text, and the text with the count once the stage is done
  'stage.understand': 'Understanding the question',
  'stage.search': 'Searching the library',
  'stage.search.done': 'Found {count} passages',
  'stage.select': 'Choosing the passages',
  'stage.select.done': 'Chose {count} passages',
  'stage.plan': 'Splitting the question into parts',
  'stage.plan.done': 'Split into {count} parts',
  'stage.read': 'Reading the commentaries',
  'stage.read.done': 'Read {count} commentaries',
  'stage.write': 'Writing',
  'stage.check': 'Checking',
  'stage.check.done': 'Checked {count} points',
  'stage.gap': 'Looking once more',
  'stage.unknown': 'Working',

  // replies the API sends as a key, not as a fixed text
  'error.generic': 'Something went wrong. Please try again.',
  'error.network': 'The connection was lost. Please try again.',
  'mode.off': 'The service is paused. Please try later.',
  'limits.address_minute': 'Too many questions at once. Please wait a minute and try again.',
  'limits.session_minute': 'Too many questions at once. Please wait a minute and try again.',
  'limits.address_day': 'You have asked many questions today. Please come back tomorrow.',
};

/** The text for a key, with {name} filled from `values`. An unknown key shows the generic error. */
export function t(key: string, values: Record<string, string | number> = {}): string {
  const text = EN[key] ?? EN['error.generic'] ?? key;
  return text.replace(/\{(\w+)\}/g, (whole, name: string) =>
    name in values ? String(values[name]) : whole,
  );
}

export function hasText(key: string): boolean {
  return key in EN;
}

/** One progress line: the stage's text, and its count once the stage is done. */
export function stageText(line: StageLine): string {
  const key = line.messageKey ?? `stage.${line.stage}`;
  if (line.status === 'done' && line.count !== null && hasText(`${key}.done`)) {
    return t(`${key}.done`, { count: line.count });
  }
  return hasText(key) ? t(key) : t('stage.unknown');
}
