// The chat page: one conversation of questions and answers in one session.
// The page holds no key and no business rule. Everything it shows comes from the API.

import { useCallback, useEffect, useRef, useState } from 'react';

import { AnswerCard } from './components/AnswerCard.tsx';
import { QuestionBox } from './components/QuestionBox.tsx';
import { LangContext } from './i18n.tsx';
import { LANGS, startLanguage, t } from './strings.ts';
import type { Lang } from './strings.ts';
import { EMPTY_VIEW, foldEvent } from './stream/answer.ts';
import type { AnswerView } from './stream/answer.ts';
import { ask } from './stream/ask.ts';
import { report } from './stream/report.ts';
import type { ReportKind } from './stream/report.ts';

export interface Turn {
  id: number;
  question: string;
  detailed: boolean; // asked again with the "detailed answer" button
  view: AnswerView;
}

const LANG_KEY = 'vedic.lang'; // the visitor's choice, in this browser only
const LANG_NAMES: Record<Lang, string> = { en: 'English', hi: 'हिन्दी' };

function savedLanguage(): string | null {
  try {
    return globalThis.localStorage?.getItem(LANG_KEY) ?? null;
  } catch {
    return null; // storage can be blocked; the page works without it
  }
}

function saveLanguage(lang: Lang): void {
  try {
    globalThis.localStorage?.setItem(LANG_KEY, lang);
  } catch {
    // nothing to do: the choice holds for this visit
  }
}

function browserLanguages(): readonly string[] {
  return typeof navigator === 'undefined' ? [] : navigator.languages;
}

export function App() {
  const [lang, setLang] = useState<Lang>(() => startLanguage(savedLanguage(), browserLanguages()));
  const [turns, setTurns] = useState<Turn[]>([]);
  const session = useRef<string | null>(null); // from X-Session-ID: follow-ups stay in one session
  const nextId = useRef(1);
  const running = useRef<AbortController | null>(null);
  const end = useRef<HTMLDivElement | null>(null);
  const busy = turns.some((turn) => turn.view.phase === 'waiting');

  const send = useCallback(
    (question: string, detailed = false) => {
      const text = question.trim();
      if (text === '' || running.current !== null) {
        return;
      }
      const id = nextId.current;
      nextId.current += 1;
      setTurns((all) => [...all, { id, question: text, detailed, view: EMPTY_VIEW }]);
      const controller = new AbortController();
      running.current = controller;
      const update = (fold: (view: AnswerView) => AnswerView) =>
        setTurns((all) => all.map((turn) => (turn.id === id ? { ...turn, view: fold(turn.view) } : turn)));
      void ask(
        { question: text, sessionId: session.current, detailed },
        {
          onEvent: (event) => update((view) => foldEvent(view, event)),
          onSession: (sessionId) => {
            session.current = sessionId;
          },
        },
        { signal: controller.signal },
      ).finally(() => {
        if (running.current === controller) {
          running.current = null;
        }
      });
    },
    [],
  );

  const sendReport = useCallback(
    (requestId: string | null, kind: ReportKind, note: string) =>
      report({ requestId: requestId ?? '', kind, note, sessionId: session.current }),
    [],
  );

  useEffect(() => () => running.current?.abort(), []);

  useEffect(() => {
    document.documentElement.lang = lang;
    document.title = t('ui.title', {}, lang);
  }, [lang]);

  const choose = (next: Lang) => {
    setLang(next);
    saveLanguage(next);
  };

  useEffect(() => {
    end.current?.scrollIntoView?.({ block: 'end', behavior: 'smooth' });
  }, [turns]);

  const say = (key: string) => t(key, {}, lang);
  return (
    <LangContext.Provider value={lang}>
      <div className="page">
        <header className="top">
          <div className="top-row">
            <h1>{say('ui.title')}</h1>
            <div className="languages" role="group" aria-label={say('ui.language')}>
              {LANGS.map((option) => (
                <button
                  type="button"
                  key={option}
                  lang={option}
                  aria-pressed={lang === option}
                  onClick={() => choose(option)}
                >
                  {LANG_NAMES[option]}
                </button>
              ))}
            </div>
          </div>
          <p className="subtitle">{say('ui.subtitle')}</p>
        </header>
        <main className="conversation">
          {turns.map((turn) => (
            <section className="turn" key={turn.id}>
              <p className="question">
                <span className="visually-hidden">{say('ui.you')}: </span>
                {turn.question}
                {turn.detailed && <span className="tag">{say('ui.detailed_tag')}</span>}
              </p>
              <AnswerCard
                view={turn.view}
                onAsk={(question) => send(question)}
                onRetry={() => send(turn.question, turn.detailed)}
                onDetailed={turn.detailed ? undefined : () => send(turn.question, true)}
                onReport={(kind, note) => sendReport(turn.view.requestId, kind, note)}
              />
            </section>
          ))}
          <div ref={end} />
        </main>
        <footer className="bottom">
          <QuestionBox busy={busy} onAsk={send} />
          <p className="privacy">{say('ui.privacy')}</p>
        </footer>
      </div>
    </LangContext.Provider>
  );
}
