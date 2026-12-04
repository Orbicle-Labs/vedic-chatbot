// One answer as the page draws it (docs/ANSWER_LAYOUT.md), from the folded view of its stream.
// References are shown exactly as code built them (rule 5). Fixed texts are shown as given.

import { useState } from 'react';

import { useStageText, useT } from '../i18n.tsx';
import { langTag } from '../strings.ts';
import { canAskDetailed, canReport, commentatorBlocks, inPlanOrder, markers, replyTag, stillWorking } from '../stream/answer.ts';
import type { AnswerView, ShownSentence, StageLine } from '../stream/answer.ts';
import type { ListData, MantraLine, Reference, ShownPassage } from '../stream/events.ts';
import { KEY_GENERIC } from '../stream/events.ts';
import type { ReportKind } from '../stream/report.ts';
import { ReportBox } from './ReportBox.tsx';

interface Props {
  view: AnswerView;
  onAsk: (question: string) => void;
  onRetry: () => void;
  onDetailed?: () => void; // absent for an answer that is already detailed
  onReport?: (kind: ReportKind, note: string) => Promise<string | null>;
}

function Actions({ view, onDetailed, onReport }: Pick<Props, 'view' | 'onDetailed' | 'onReport'>) {
  const t = useT();
  const detailed = onDetailed !== undefined && canAskDetailed(view);
  const reportable = onReport !== undefined && canReport(view);
  if (!detailed && !reportable) {
    return null;
  }
  return (
    <div className="actions">
      {detailed && (
        <button type="button" className="detailed" onClick={onDetailed}>
          {t('ui.detailed')}
        </button>
      )}
      {onReport !== undefined && reportable && <ReportBox key={view.requestId} onSend={onReport} />}
    </div>
  );
}

export function AnswerCard({ view, onAsk, onRetry, onDetailed, onReport }: Props) {
  const t = useT();
  if (view.phase === 'error') {
    return (
      <div className="answer error" role="alert">
        <p>{view.fixedText ?? t(view.messageKey ?? KEY_GENERIC)}</p>
        <button type="button" onClick={onRetry}>
          {t('ui.retry')}
        </button>
        <Actions view={view} onReport={onReport} />
      </div>
    );
  }
  // A list's line, the passages-only line and a reply with no sentences go above; a partial
  // answer's line goes below the sentences it qualifies.
  const lineOnTop = view.list !== null || view.passages.length > 0 || view.sentences.length === 0;
  // The reply's own language, once the stream has said it; the page's labels keep the page's.
  const replyLang = langTag(replyTag(view));
  return (
    <div className="answer" aria-live="polite" aria-busy={view.phase === 'waiting'}>
      {view.mantras.length > 0 && <Mantras mantras={view.mantras} />}
      {stillWorking(view) && <Progress stages={view.stages} />}
      {view.decision === 'approved' && <p className="approved">{t('ui.approved')}</p>}
      {view.fixedText !== null && lineOnTop && (
        <p className="fixed" lang={replyLang}>
          {view.fixedText}
        </p>
      )}
      {view.clarify !== null && (
        <div className="clarify" lang={replyLang}>
          <p>{view.clarify.question}</p>
          <div className="choices">
            {view.clarify.options.map((option) => (
              <button type="button" key={option} onClick={() => onAsk(option)}>
                {option}
              </button>
            ))}
          </div>
        </div>
      )}
      {view.list !== null && <ListAnswer list={view.list} onAsk={onAsk} />}
      {view.passages.length > 0 && <Passages passages={view.passages} />}
      {view.sentences.length > 0 && <Body view={view} lang={replyLang} />}
      {view.fixedText !== null && !lineOnTop && (
        <p className="fixed partial" lang={replyLang}>
          {view.fixedText}
        </p>
      )}
      {view.references.length > 0 && view.passages.length === 0 && (
        <section className="references">
          <h2>{t('ui.references')}</h2>
          <ol>
            {view.references.map((reference, index) => (
              <li key={`${reference.mantra_id}|${reference.work_id ?? ''}|${index}`} value={index + 1}>
                {reference.display}
              </li>
            ))}
          </ol>
        </section>
      )}
      {view.related.length > 0 && <Related references={view.related} onAsk={onAsk} />}
      <Actions view={view} onDetailed={onDetailed} onReport={onReport} />
    </div>
  );
}

function Progress({ stages }: { stages: StageLine[] }) {
  const stageText = useStageText();
  return (
    <ul className="progress">
      {stages.map((line) => (
        <li key={line.stage} className={line.status === 'start' ? 'current' : 'finished'}>
          {stageText(line)}
        </li>
      ))}
    </ul>
  );
}

function Body({ view, lang }: { view: AnswerView; lang: string | undefined }) {
  const parts = new Map(view.parts.map((part) => [part.number, part.question]));
  let shownPart: number | null = null;
  return (
    <div className="body" lang={lang}>
      {commentatorBlocks(inPlanOrder(view.sentences)).map((block, index) => {
        const heading = block.part !== null && block.part !== shownPart ? parts.get(block.part) : undefined;
        shownPart = block.part;
        return (
          <div key={index}>
            {heading !== undefined && <h3 className="part">{heading}</h3>}
            <div className="block">
              {block.sentences.map((sentence, i) => (
                <SentenceLine key={i} sentence={sentence} numbers={view.numbers} />
              ))}
            </div>
          </div>
        );
      })}
    </div>
  );
}

function SentenceLine({ sentence, numbers }: { sentence: ShownSentence; numbers: Record<string, number> }) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const shown = markers(sentence, numbers);
  // A quote is shown only when code found it word for word in the stored passage (rule 6).
  const quotes = sentence.citations.filter((citation) => citation.cited_text.trim() !== '');
  return (
    <p className="sentence">
      {sentence.text}
      {shown.length > 0 && (
        <button
          type="button"
          className="marker"
          aria-expanded={open}
          aria-label={`${t('ui.quote')} ${shown.join(', ')}`}
          onClick={() => setOpen(!open)}
        >
          {shown.map((n) => `[${n}]`).join('')}
        </button>
      )}
      {open && quotes.length > 0 && (
        <span className="quotes">
          {quotes.map((citation, i) => (
            <q key={i} className="quote">
              {citation.cited_text.trim()}
            </q>
          ))}
        </span>
      )}
    </p>
  );
}

function ListAnswer({ list, onAsk }: { list: ListData; onAsk: (question: string) => void }) {
  const t = useT();
  return (
    <div className="list">
      <p className="list-total">{t('ui.list_total', { count: list.total })}</p>
      {list.rows.map((row, index) => (
        <details key={`${row.name}|${index}`} open={index === 0}>
          <summary>
            {row.name} · {row.count}
          </summary>
          <MantraButtons references={row.references} onAsk={onAsk} />
          {row.count > row.references.length && (
            <p className="more">{t('ui.more', { count: row.count - row.references.length })}</p>
          )}
        </details>
      ))}
    </div>
  );
}

/** The mantra line above the answer (#137, D-70): each mantra the question names, under its
 *  reference, exactly as stored. It comes first, before the progress lines, so nothing above it
 *  moves when they go. Vedic Sanskrit, so tagged sa. */
function Mantras({ mantras }: { mantras: MantraLine[] }) {
  const t = useT();
  return (
    <section className="mantra-line" aria-label={t('ui.mantra')}>
      {mantras.map((mantra, index) => (
        <figure key={`${mantra.mantra_id}|${index}`}>
          <figcaption>{mantra.display}</figcaption>
          <p lang="sa">{mantra.text}</p>
        </figure>
      ))}
    </section>
  );
}

function Passages({ passages }: { passages: ShownPassage[] }) {
  return (
    <div className="passages">
      {passages.map((passage) => (
        <figure key={passage.passage_id}>
          <figcaption>{passage.reference.display}</figcaption>
          <blockquote>{passage.text}</blockquote>
        </figure>
      ))}
    </div>
  );
}

function Related({ references, onAsk }: { references: Reference[]; onAsk: (question: string) => void }) {
  // Related mantras are never sources: no number and no marker. A tap asks about the mantra.
  const t = useT();
  return (
    <section className="related">
      <h2>{t('ui.related')}</h2>
      <MantraButtons references={references} onAsk={onAsk} />
    </section>
  );
}

function MantraButtons({ references, onAsk }: { references: Reference[]; onAsk: (question: string) => void }) {
  return (
    <ul className="mantras">
      {references.map((reference) => (
        <li key={reference.mantra_id}>
          <button type="button" onClick={() => onAsk(reference.display)}>
            {reference.display}
          </button>
        </li>
      ))}
    </ul>
  );
}
