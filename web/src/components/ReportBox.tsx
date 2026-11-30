// "Report this answer": a small form under the answer. It sends the kind and an optional note
// with the answer's request ID, and says thank you. The note carries a reminder: no personal details.
//
// Each step replaces the control the reader just used, so the keyboard focus moves with it: to
// the chosen kind when the form opens, back to the button when it is cancelled, to the thanks
// when the report is stored, and to the message when it is not. Never on the first draw.

import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';

import { useT } from '../i18n.tsx';
import { MAX_NOTE_CHARS, REPORT_KINDS } from '../stream/report.ts';
import type { ReportKind } from '../stream/report.ts';

interface Props {
  // null when the report was stored, else the message key of what went wrong
  onSend: (kind: ReportKind, note: string) => Promise<string | null>;
}

type State = 'closed' | 'open' | 'sending' | 'sent';
type FocusTarget = 'opener' | 'choice' | 'thanks' | 'failure';

export function ReportBox({ onSend }: Props) {
  const t = useT();
  const [state, setState] = useState<State>('closed');
  const [kind, setKind] = useState<ReportKind>('wrong');
  const [note, setNote] = useState('');
  const [failure, setFailure] = useState<string | null>(null);
  const focusNext = useRef<FocusTarget | null>(null);
  const opener = useRef<HTMLButtonElement | null>(null);
  const choice = useRef<HTMLInputElement | null>(null);
  const thanks = useRef<HTMLParagraphElement | null>(null);
  const problem = useRef<HTMLParagraphElement | null>(null);

  useEffect(() => {
    const target = focusNext.current;
    if (target === null) return;
    focusNext.current = null;
    const element = { opener, choice, thanks, failure: problem }[target].current;
    element?.focus();
  });

  const go = (next: State, focus: FocusTarget) => {
    focusNext.current = focus;
    setState(next);
  };

  if (state === 'sent') {
    return (
      <p className="report-thanks" role="status" tabIndex={-1} ref={thanks}>
        {t('ui.report_thanks')}
      </p>
    );
  }
  if (state === 'closed') {
    return (
      <button type="button" className="link" ref={opener} onClick={() => go('open', 'choice')}>
        {t('ui.report')}
      </button>
    );
  }

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setState('sending');
    setFailure(null);
    const result = await onSend(kind, note);
    if (result === null) {
      go('sent', 'thanks');
    } else {
      setFailure(result);
      go('open', 'failure');
    }
  };

  return (
    <form className="report" onSubmit={submit}>
      <fieldset>
        <legend>{t('ui.report_title')}</legend>
        {REPORT_KINDS.map((option) => (
          <label key={option}>
            <input
              type="radio"
              name="kind"
              value={option}
              checked={kind === option}
              ref={kind === option ? choice : undefined}
              onChange={() => setKind(option)}
            />
            {t(`ui.report_kind.${option}`)}
          </label>
        ))}
      </fieldset>
      <textarea
        rows={2}
        maxLength={MAX_NOTE_CHARS}
        placeholder={t('ui.report_note')}
        aria-label={t('ui.report_note')}
        value={note}
        onChange={(event) => setNote(event.target.value)}
      />
      {failure !== null && (
        <p className="report-failure" role="alert" tabIndex={-1} ref={problem}>
          {t(failure)}
        </p>
      )}
      <div className="report-row">
        <button type="submit" disabled={state === 'sending'}>
          {state === 'sending' ? t('ui.report_sending') : t('ui.report_send')}
        </button>
        <button type="button" className="link" onClick={() => go('closed', 'opener')}>
          {t('ui.cancel')}
        </button>
      </div>
    </form>
  );
}
