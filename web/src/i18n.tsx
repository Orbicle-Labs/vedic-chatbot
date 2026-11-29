// The interface language for the components: one context, and hooks that bind it.

import { createContext, useContext } from 'react';

import { stageText, t } from './strings.ts';
import type { Lang, Values } from './strings.ts';
import type { StageLine } from './stream/answer.ts';

export const LangContext = createContext<Lang>('en');

export function useLang(): Lang {
  return useContext(LangContext);
}

/** `t` in the interface language. */
export function useT(): (key: string, values?: Values) => string {
  const lang = useLang();
  return (key, values = {}) => t(key, values, lang);
}

export function useStageText(): (line: StageLine) => string {
  const lang = useLang();
  return (line) => stageText(line, lang);
}
