// The chat page: one conversation of questions and answers in one session.
// The page holds no key and no business rule. Everything it shows comes from the API.

import { useCallback, useEffect, useRef, useState } from 'react';

import { AnswerCard } from './components/AnswerCard.tsx';
import { QuestionBox } from './components/QuestionBox.tsx';
import { RevealContext, useReducedMotion } from './components/reveal.tsx';
import { LANG_NAMES, LangContext, browserLanguages, saveLanguage, savedLanguage } from './i18n.tsx';
import { LANGS, langTag, startLanguage, t } from './strings.ts';
import type { Lang } from './strings.ts';
import { EMPTY_VIEW, foldEvent, replyTag } from './stream/answer.ts';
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

/** The visitor's question above its answer, tagged like the answer: hi-Latn for Roman Hindi,
 *  not hi (audit 2.4, X on 7dbedf2). */
export function QuestionLine({ turn, say }: { turn: Turn; say: (key: string) => string }) {
  return (
    <p className="question">
      <span className="visually-hidden">{say('ui.you')}: </span>
      <span lang={langTag(replyTag(turn.view))}>{turn.question}</span>
      {turn.detailed && <span className="tag">{say('ui.detailed_tag')}</span>}
    </p>
  );
}

/** The page's mark: an open book, drawn in the page's own markup (no image file, no inline style). */
function Emblem() {
  return (
    <span className="emblem" aria-hidden="true">
      <svg viewBox="0 0 24 24" focusable="false">
        <path
          d="M12 6.6C10.3 5.3 7.7 4.7 4 4.8v12.6c3.7-.1 6.3.5 8 1.8 1.7-1.3 4.3-1.9 8-1.8V4.8c-3.7-.1-6.3.5-8 1.8Zm0 0v12.6"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.6"
          strokeLinejoin="round"
        />
      </svg>
    </span>
  );
}

/** Before the first question: what the page does, in three lines. */
function Welcome({ say }: { say: (key: string) => string }) {
  return (
    <section className="welcome" aria-labelledby="welcome-title">
      <h2 id="welcome-title">{say('ui.welcome_title')}</h2>
      <ol>
        <li>{say('ui.welcome_1')}</li>
        <li>{say('ui.welcome_2')}</li>
        <li>{say('ui.welcome_3')}</li>
      </ol>
    </section>
  );
}

export function App() {
  const [lang, setLang] = useState<Lang>(() => startLanguage(savedLanguage(), browserLanguages()));
  const [turns, setTurns] = useState<Turn[]>([]);
  const session = useRef<string | null>(null); // from X-Session-ID: follow-ups stay in one session
  const nextId = useRef(1);
  const running = useRef<AbortController | null>(null);
  const latest = useRef<HTMLElement | null>(null);
  const reducedMotion = useReducedMotion();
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

  // A new question comes to the top of the view, and its answer grows below it, so the visitor
  // reads from the start of the answer. The page does not chase the words as they appear.
  useEffect(() => {
    latest.current?.scrollIntoView?.({ block: 'start', behavior: reducedMotion ? 'auto' : 'smooth' });
  }, [turns.length, reducedMotion]);

  const say = (key: string) => t(key, {}, lang);
  return (
    <LangContext.Provider value={lang}>
      <RevealContext.Provider value={!reducedMotion}>
        <div className="page">
          <header className="top">
            <div className="top-row">
              <div className="brand">
                <Emblem />
                <div>
                  <h1>{say('ui.title')}</h1>
                  <p className="subtitle">{say('ui.subtitle')}</p>
                </div>
              </div>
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
          </header>
          <main className="conversation">
            {turns.length === 0 && <Welcome say={say} />}
            {turns.map((turn, index) => (
              <section className="turn" key={turn.id} ref={index === turns.length - 1 ? latest : undefined}>
                <QuestionLine turn={turn} say={say} />
                <AnswerCard
                  view={turn.view}
                  onAsk={(question) => send(question)}
                  onRetry={() => send(turn.question, turn.detailed)}
                  onDetailed={turn.detailed ? undefined : () => send(turn.question, true)}
                  onReport={(kind, note) => sendReport(turn.view.requestId, kind, note)}
                />
              </section>
            ))}
          </main>
          <footer className="bottom">
            <QuestionBox busy={busy} onAsk={send} />
            <p className="privacy">{say('ui.privacy')}</p>
          </footer>
        </div>
      </RevealContext.Provider>
    </LangContext.Provider>
  );
}
