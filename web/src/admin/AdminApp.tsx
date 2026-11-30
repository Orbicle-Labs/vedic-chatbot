// The admin page (admin.html): the review screen (X2.1) and the page of numbers (X4.1).
// Its own entry, so none of it ships with the public chat page. The API checks every call;
// the token is asked for once and kept in this tab only.

import { useCallback, useEffect, useRef, useState } from 'react';
import type { FormEvent, ReactNode } from 'react';

import { LANG_NAMES, LangContext, browserLanguages, saveLanguage, savedLanguage } from '../i18n.tsx';
import { LANGS, startLanguage } from '../strings.ts';
import type { Lang } from '../strings.ts';
import { listItems } from './api.ts';
import { useAt } from './lang.tsx';
import { NumbersScreen } from './NumbersScreen.tsx';
import { ReviewScreen } from './ReviewScreen.tsx';
import { at } from './texts.ts';

const TOKEN_KEY = 'vedic.admin.token';

function readToken(): string | null {
  try {
    return globalThis.sessionStorage?.getItem(TOKEN_KEY) ?? null;
  } catch {
    return null;
  }
}

function keepToken(token: string | null): void {
  try {
    if (token === null) {
      globalThis.sessionStorage?.removeItem(TOKEN_KEY);
    } else {
      globalThis.sessionStorage?.setItem(TOKEN_KEY, token);
    }
  } catch {
    // storage blocked: the token holds until the page is reloaded
  }
}

type Tab = 'review' | 'numbers';

export function AdminApp() {
  const [lang, setLang] = useState<Lang>(() => startLanguage(savedLanguage(), browserLanguages()));
  const [token, setToken] = useState<string | null>(readToken);
  const [tab, setTab] = useState<Tab>('review');
  const [refused, setRefused] = useState<string | null>(null);
  const title = useRef<HTMLHeadingElement | null>(null);
  const justOpened = useRef(false);

  useEffect(() => {
    if (token !== null && justOpened.current) {
      justOpened.current = false;
      title.current?.focus(); // the gate the keyboard was in is gone
    }
  }, [token]);

  const close = useCallback((reason: string | null = null) => {
    keepToken(null);
    setToken(null);
    setRefused(reason);
  }, []);
  const onUnauthorized = useCallback(() => close('admin.unauthorized'), [close]);

  useEffect(() => {
    document.documentElement.lang = lang;
    document.title = at('admin.title', {}, lang);
  }, [lang]);

  const say = (key: string) => at(key, {}, lang);
  const languages = (
    <div className="languages" role="group" aria-label={lang === 'hi' ? 'भाषा' : 'Language'}>
      {LANGS.map((option) => (
        <button
          type="button"
          key={option}
          lang={option}
          aria-pressed={lang === option}
          onClick={() => {
            setLang(option);
            saveLanguage(option);
          }}
        >
          {LANG_NAMES[option]}
        </button>
      ))}
    </div>
  );

  return (
    <LangContext.Provider value={lang}>
      {token === null ? (
        <TokenGate
          refused={refused}
          languages={languages}
          onToken={(accepted) => {
            justOpened.current = true;
            keepToken(accepted);
            setToken(accepted);
            setRefused(null);
          }}
        />
      ) : (
        <div className="admin">
          <header className="admin-top">
            <h1 tabIndex={-1} ref={title}>
              {say('admin.title')}
            </h1>
            <nav className="admin-tabs">
              {(['review', 'numbers'] as const).map((name) => (
                <button type="button" key={name} aria-pressed={tab === name} onClick={() => setTab(name)}>
                  {say(`admin.tab.${name}`)}
                </button>
              ))}
            </nav>
            {languages}
            <button type="button" className="link" onClick={() => close()}>
              {say('admin.close')}
            </button>
          </header>
          {tab === 'review' ? (
            <ReviewScreen token={token} onUnauthorized={onUnauthorized} />
          ) : (
            <NumbersScreen token={token} onUnauthorized={onUnauthorized} />
          )}
        </div>
      )}
    </LangContext.Provider>
  );
}

interface GateProps {
  refused: string | null;
  languages: ReactNode;
  onToken: (token: string) => void;
}

function TokenGate({ refused, languages, onToken }: GateProps) {
  const at = useAt();
  const [text, setText] = useState('');
  const [checking, setChecking] = useState(false);
  const [problem, setProblem] = useState<string | null>(refused);
  const field = useRef<HTMLInputElement | null>(null);

  // The gate's one task is the token: it takes the focus when it appears, on the first visit
  // and after the session was closed or refused.
  useEffect(() => {
    field.current?.focus();
  }, []);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const candidate = text.trim();
    if (candidate === '') {
      return;
    }
    setChecking(true);
    const result = await listItems(candidate, 'draft', null);
    setChecking(false);
    if (result.ok) {
      onToken(candidate);
    } else {
      setProblem(result.key);
    }
  };

  return (
    <form className="admin gate" onSubmit={submit}>
      {languages}
      <h1>{at('admin.title')}</h1>
      <label htmlFor="token">{at('admin.token_label')}</label>
      <input
        ref={field}
        id="token"
        type="password"
        autoComplete="off"
        value={text}
        onChange={(event) => setText(event.target.value)}
      />
      <p className="hint">{at('admin.token_hint')}</p>
      {problem !== null && (
        <p className="problem" role="alert">
          {at(problem)}
        </p>
      )}
      <button type="submit" disabled={checking || text.trim() === ''}>
        {checking ? at('admin.checking') : at('admin.open')}
      </button>
    </form>
  );
}
