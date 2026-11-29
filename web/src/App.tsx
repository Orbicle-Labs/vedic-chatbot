// The chat page: one conversation of questions and answers in one session.
// The page holds no key and no business rule. Everything it shows comes from the API.

import { useCallback, useEffect, useRef, useState } from 'react';

import { AnswerCard } from './components/AnswerCard.tsx';
import { QuestionBox } from './components/QuestionBox.tsx';
import { t } from './strings.ts';
import { EMPTY_VIEW, foldEvent } from './stream/answer.ts';
import type { AnswerView } from './stream/answer.ts';
import { ask } from './stream/ask.ts';

export interface Turn {
  id: number;
  question: string;
  view: AnswerView;
}

export function App() {
  const [turns, setTurns] = useState<Turn[]>([]);
  const session = useRef<string | null>(null); // from X-Session-ID: follow-ups stay in one session
  const nextId = useRef(1);
  const running = useRef<AbortController | null>(null);
  const end = useRef<HTMLDivElement | null>(null);
  const busy = turns.some((turn) => turn.view.phase === 'waiting');

  const send = useCallback(
    (question: string) => {
      const text = question.trim();
      if (text === '' || running.current !== null) {
        return;
      }
      const id = nextId.current;
      nextId.current += 1;
      setTurns((all) => [...all, { id, question: text, view: EMPTY_VIEW }]);
      const controller = new AbortController();
      running.current = controller;
      const update = (fold: (view: AnswerView) => AnswerView) =>
        setTurns((all) => all.map((turn) => (turn.id === id ? { ...turn, view: fold(turn.view) } : turn)));
      void ask(
        { question: text, sessionId: session.current },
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

  useEffect(() => () => running.current?.abort(), []);

  useEffect(() => {
    end.current?.scrollIntoView?.({ block: 'end', behavior: 'smooth' });
  }, [turns]);

  return (
    <div className="page">
      <header className="top">
        <h1>{t('ui.title')}</h1>
        <p className="subtitle">{t('ui.subtitle')}</p>
      </header>
      <main className="conversation">
        {turns.map((turn) => (
          <section className="turn" key={turn.id}>
            <p className="question">
              <span className="visually-hidden">{t('ui.you')}: </span>
              {turn.question}
            </p>
            <AnswerCard view={turn.view} onAsk={send} onRetry={() => send(turn.question)} />
          </section>
        ))}
        <div ref={end} />
      </main>
      <footer className="bottom">
        <QuestionBox busy={busy} onAsk={send} />
      </footer>
    </div>
  );
}
