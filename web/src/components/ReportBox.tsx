// "Report this answer": a small form under the answer. It sends the kind and an optional note
// with the answer's request ID, and says thank you. The note carries a reminder: no personal details.

import { useState } from 'react';
import type { FormEvent } from 'react';

import { useT } from '../i18n.tsx';
import { MAX_NOTE_CHARS, REPORT_KINDS } from '../stream/report.ts';
import type { ReportKind } from '../stream/report.ts';

interface Props {
  // null when the report was stored, else the message key of what went wrong
  onSend: (kind: ReportKind, note: string) => Promise<string | null>;
}

type State = 'closed' | 'open' | 'sending' | 'sent';

export function ReportBox({ onSend }: Props) {
  const t = useT();
  const [state, setState] = useState<State>('closed');
  const [kind, setKind] = useState<ReportKind>('wrong');
  const [note, setNote] = useState('');
  const [failure, setFailure] = useState<string | null>(null);

  if (state === 'sent') {
    return (
      <p className="report-thanks" role="status">
        {t('ui.report_thanks')}
      </p>
    );
  }
  if (state === 'closed') {
    return (
      <button type="button" className="link" onClick={() => setState('open')}>
        {t('ui.report')}
      </button>
    );
  }

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setState('sending');
    setFailure(null);
    const problem = await onSend(kind, note);
    if (problem === null) {
      setState('sent');
    } else {
      setFailure(problem);
      setState('open');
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
        <p className="report-failure" role="alert">
          {t(failure)}
        </p>
      )}
      <div className="report-row">
        <button type="submit" disabled={state === 'sending'}>
          {state === 'sending' ? t('ui.report_sending') : t('ui.report_send')}
        </button>
        <button type="button" className="link" onClick={() => setState('closed')}>
          {t('ui.cancel')}
        </button>
      </div>
    </form>
  );
}
