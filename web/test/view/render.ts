// Loaded through Vite by view.test.ts, so the components and react-dom/server share one React.
// (Imported straight from Node, React could load twice on Windows: once under C:/ and once
// under c:/, and the hooks then fail.)

import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';

import { App } from '../../src/App.tsx';
import { AnswerCard } from '../../src/components/AnswerCard.tsx';
import type { AnswerView } from '../../src/stream/answer.ts';

export function renderCard(view: AnswerView): string {
  return renderToStaticMarkup(createElement(AnswerCard, { view, onAsk: () => {}, onRetry: () => {} }));
}

export function renderApp(): string {
  return renderToStaticMarkup(createElement(App));
}
