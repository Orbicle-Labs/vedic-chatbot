// The admin screens' texts in the page's language, from the same context as the chat page.

import { useLang } from '../i18n.tsx';
import { at, code, refusalText, stageName, unservableName } from './texts.ts';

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

export function useUnservableName(): (why: string) => string {
  const lang = useLang();
  return (why) => unservableName(why, lang);
}

export function useRefusal(): (key: string, reason?: string) => string {
  const lang = useLang();
  return (key, reason) => refusalText(key, reason, lang);
}
