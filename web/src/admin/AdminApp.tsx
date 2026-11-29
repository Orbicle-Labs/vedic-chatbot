// The admin page (admin.html): the review screen (X2.1) and the page of numbers (X4.1).
// Its own entry, so none of it ships with the public chat page. The API checks every call;
// the token is asked for once and kept in this tab only.

import { useCallback, useState } from 'react';
import type { FormEvent } from 'react';

import { listItems } from './api.ts';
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
  const [token, setToken] = useState<string | null>(readToken);
  const [tab, setTab] = useState<Tab>('review');
  const [refused, setRefused] = useState<string | null>(null);

  const close = useCallback((reason: string | null = null) => {
    keepToken(null);
    setToken(null);
    setRefused(reason);
  }, []);
  const onUnauthorized = useCallback(() => close('admin.unauthorized'), [close]);

  if (token === null) {
    return (
      <TokenGate
        refused={refused}
        onToken={(accepted) => {
          keepToken(accepted);
          setToken(accepted);
          setRefused(null);
        }}
      />
    );
  }
  return (
    <div className="admin">
      <header className="admin-top">
        <h1>{at('admin.title')}</h1>
        <nav className="admin-tabs">
          {(['review', 'numbers'] as const).map((name) => (
            <button type="button" key={name} aria-pressed={tab === name} onClick={() => setTab(name)}>
              {at(`admin.tab.${name}`)}
            </button>
          ))}
        </nav>
        <button type="button" className="link" onClick={() => close()}>
          {at('admin.close')}
        </button>
      </header>
      {tab === 'review' ? (
        <ReviewScreen token={token} onUnauthorized={onUnauthorized} />
      ) : (
        <NumbersScreen token={token} onUnauthorized={onUnauthorized} />
      )}
    </div>
  );
}

function TokenGate({ refused, onToken }: { refused: string | null; onToken: (token: string) => void }) {
  const [text, setText] = useState('');
  const [checking, setChecking] = useState(false);
  const [problem, setProblem] = useState<string | null>(refused);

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
      <h1>{at('admin.title')}</h1>
      <label htmlFor="token">{at('admin.token_label')}</label>
      <input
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
