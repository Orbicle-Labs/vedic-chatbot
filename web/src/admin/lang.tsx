// The admin screens' texts in the page's language, from the same context as the chat page.

import { useLang } from '../i18n.tsx';
import { at, code, stageName } from './texts.ts';

export function useAt(): (key: string, values?: Record<string, string | number>) => string {
  const lang = useLang();
  return (key, values = {}) => at(key, values, lang);
}

export function useCode(): (value: string) => string {
  const lang = useLang();
  return (value) => code(value, lang);
}

export function useStageName(): (value: string) => string {
  const lang = useLang();
  return (value) => stageName(value, lang);
}
