// Loaded through Vite by admin.test.ts, as render.ts is, so the component and react-dom/server
// share one React: a review list's row line, which the list draws only after the API answers.

import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';

import { ItemMeta } from '../../src/admin/ReviewScreen.tsx';
import type { ItemSummary } from '../../src/admin/types.ts';
import { LangContext } from '../../src/i18n.tsx';
import type { Lang } from '../../src/strings.ts';

export function renderItemMeta(item: ItemSummary, lang: Lang = 'en'): string {
  return renderToStaticMarkup(createElement(LangContext.Provider, { value: lang }, createElement(ItemMeta, { item })));
}
