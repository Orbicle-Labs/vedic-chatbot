// The interface language for the components: one context, and hooks that bind it.

import { createContext, useContext } from 'react';

import { stageText, t } from './strings.ts';
import type { Lang, Values } from './strings.ts';
import type { StageLine } from './stream/answer.ts';

export const LangContext = createContext<Lang>('en');

const LANG_KEY = 'vedic.lang'; // the visitor's choice, in this browser only, for both pages
export const LANG_NAMES: Record<Lang, string> = { en: 'English', hi: 'हिन्दी' };

export function savedLanguage(): string | null {
  try {
    return globalThis.localStorage?.getItem(LANG_KEY) ?? null;
  } catch {
    return null; // storage can be blocked; the page works without it
  }
}

export function saveLanguage(lang: Lang): void {
  try {
    globalThis.localStorage?.setItem(LANG_KEY, lang);
  } catch {
    // nothing to do: the choice holds for this visit
  }
}

export function browserLanguages(): readonly string[] {
  return typeof navigator === 'undefined' ? [] : navigator.languages;
}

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
