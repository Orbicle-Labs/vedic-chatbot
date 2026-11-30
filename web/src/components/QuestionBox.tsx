import { useRef, useState } from 'react';
import type { FormEvent, KeyboardEvent } from 'react';

import { useT } from '../i18n.tsx';

export const MAX_QUESTION_CHARS = 1000; // ARCHITECTURE 11: the API refuses longer questions

interface Props {
  busy: boolean;
  onAsk: (question: string) => void;
}

export function QuestionBox({ busy, onAsk }: Props) {
  const t = useT();
  const [text, setText] = useState('');
  const field = useRef<HTMLTextAreaElement | null>(null);
  const left = MAX_QUESTION_CHARS - text.length;
  const ready = !busy && text.trim() !== '';

  const submit = (event?: FormEvent) => {
    event?.preventDefault();
    if (ready) {
      onAsk(text);
      setText('');
      // Asked with the button, which is now disabled: the keyboard goes back to the question.
      field.current?.focus();
    }
  };

  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    // Enter asks; Shift+Enter starts a new line. Not while an input method is composing.
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      submit(event);
    }
  };

  return (
    <form className="ask" onSubmit={submit}>
      <label className="visually-hidden" htmlFor="question">
        {t('ui.placeholder')}
      </label>
      <textarea
        ref={field}
        id="question"
        name="question"
        rows={2}
        maxLength={MAX_QUESTION_CHARS}
        placeholder={t('ui.placeholder')}
        value={text}
        onChange={(event) => setText(event.target.value)}
        onKeyDown={onKeyDown}
      />
      <div className="ask-row">
        <span className="chars-left" aria-live="polite">
          {left < 100 ? t('ui.chars_left', { count: left }) : ''}
        </span>
        <button type="submit" disabled={!ready}>
          {busy ? t('ui.asking') : t('ui.ask')}
        </button>
      </div>
    </form>
  );
}
