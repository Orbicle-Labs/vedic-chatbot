// Loaded through Vite by view.test.ts, so the components and react-dom/server share one React.
// (Imported straight from Node, React could load twice on Windows: once under C:/ and once
// under c:/, and the hooks then fail.)

import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';

import { AdminApp } from '../../src/admin/AdminApp.tsx';
import { NumbersBody } from '../../src/admin/NumbersScreen.tsx';
import { ItemBody, ReviewScreen } from '../../src/admin/ReviewScreen.tsx';
import type { ItemDetail, Numbers } from '../../src/admin/types.ts';
import { App, QuestionLine } from '../../src/App.tsx';
import type { Turn } from '../../src/App.tsx';
import { AnswerCard } from '../../src/components/AnswerCard.tsx';
import { RevealContext } from '../../src/components/reveal.tsx';
import { LangContext } from '../../src/i18n.tsx';
import type { Lang } from '../../src/strings.ts';
import type { AnswerView } from '../../src/stream/answer.ts';

export interface CardOptions {
  plain?: boolean; // without the detailed-answer and report actions
  detailedTurn?: boolean;
  lang?: Lang;
  reveal?: boolean; // words one after another, as App turns it on: the first draw shows none yet
}

/** The card as App draws it: with the detailed-answer and report actions, unless `plain`. */
export function renderCard(view: AnswerView, options: CardOptions = {}): string {
  const actions = options.plain
    ? {}
    : {
        onDetailed: options.detailedTurn ? undefined : () => {},
        onReport: async () => null,
      };
  const card = createElement(AnswerCard, { view, onAsk: () => {}, onRetry: () => {}, ...actions });
  const revealed = createElement(RevealContext.Provider, { value: options.reveal ?? false }, card);
  return renderToStaticMarkup(createElement(LangContext.Provider, { value: options.lang ?? 'en' }, revealed));
}

/** The visitor's question line of one turn, as App draws it above the answer. */
export function renderQuestion(turn: Turn): string {
  return renderToStaticMarkup(createElement(QuestionLine, { turn, say: (key: string) => key }));
}

export function renderApp(): string {
  return renderToStaticMarkup(createElement(App));
}

export function renderAdmin(): string {
  return renderToStaticMarkup(createElement(AdminApp));
}

export function renderItem(item: ItemDetail, saved: string | null = null, lang: Lang = 'en'): string {
  const body = createElement(ItemBody, { item, saved, onApprove: async () => {}, onRetire: async () => {} });
  return renderToStaticMarkup(createElement(LangContext.Provider, { value: lang }, body));
}

/** The review screen as first drawn: its lists' buttons, before any list has loaded. */
export function renderReview(lang: Lang = 'en'): string {
  const screen = createElement(ReviewScreen, { token: 'invented-token', onUnauthorized: () => {} });
  return renderToStaticMarkup(createElement(LangContext.Provider, { value: lang }, screen));
}

export function renderNumbers(numbers: Numbers, lang: Lang = 'en'): string {
  return renderToStaticMarkup(createElement(LangContext.Provider, { value: lang }, createElement(NumbersBody, { numbers })));
}
