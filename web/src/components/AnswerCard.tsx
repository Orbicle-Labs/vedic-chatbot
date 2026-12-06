// One answer as the page draws it (docs/ANSWER_LAYOUT.md), from the folded view of its stream.
// References are shown exactly as code built them (rule 5). Fixed texts are shown as given.
//
// X8.2: when the server sent a summary, it stands on top as the answer, and the statements, each
// with its reference, sit in a fold that opens on a tap. X8.3: the checked text, and only that,
// appears word by word as it arrives; a finished answer is announced once to a screen reader.

import { useId, useState } from 'react';
import type { ReactNode } from 'react';

import { useStageText, useT } from '../i18n.tsx';
import { langTag } from '../strings.ts';
import {
  answerReady,
  canAskDetailed,
  canReport,
  commentatorBlocks,
  currentStage,
  inPlanOrder,
  markers,
  replyTag,
  shownSummary,
  stillWorking,
  waitsForSummary,
} from '../stream/answer.ts';
import type { AnswerView, ShownSentence, StageLine } from '../stream/answer.ts';
import type { ListData, MantraLine, Reference, ShownPassage, SummaryData } from '../stream/events.ts';
import { KEY_GENERIC } from '../stream/events.ts';
import type { ReportKind } from '../stream/report.ts';
import { firstWords, wordCount, wordsShown } from '../stream/reveal.ts';
import { ReportBox } from './ReportBox.tsx';
import { useReveal, useSeconds } from './reveal.tsx';

interface Props {
  view: AnswerView;
  onAsk: (question: string) => void;
  onRetry: () => void;
  onDetailed?: () => void; // absent for an answer that is already detailed
  onReport?: (kind: ReportKind, note: string) => Promise<string | null>;
}

/** Words shown of one sentence: a number while it is being revealed, null when it shows whole. */
type Shown = (sentence: ShownSentence) => number | null;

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
  const stageText = useStageText();

  // The run of text the cursor walks: the summary once it came, else the statements in reading
  // order. Text outside the run shows whole: the statements, folded under a summary. While a
  // summary the server planned may still come, nothing is walked: the statements collect in the
  // closed fold, and the summary is the first text typed.
  const summary = shownSummary(view);
  const waiting = waitsForSummary(view);
  const [foldOpen, setFoldOpen] = useState(false);
  const [readEarly, setReadEarly] = useState(false); // opened while the summary was awaited
  const statements = inPlanOrder(view.sentences);
  const run = summary !== null ? 'summary' : waiting ? 'held' : 'statements';
  const texts = run === 'summary' ? (summary?.sentences ?? []).map((s) => s.text) : run === 'held' ? [] : statements.map((s) => s.text);
  const counts = texts.map(wordCount);
  const total = counts.reduce((sum, n) => sum + n, 0);
  // Statements the visitor already read in the fold are never typed out again.
  const revealed = useReveal(run, total, run === 'statements' && readEarly);
  const shownWords = wordsShown(counts, revealed);
  const revealing = revealed < total;
  const statementWords = new Map<ShownSentence, number>();
  if (run === 'statements') {
    statements.forEach((sentence, i) => statementWords.set(sentence, shownWords[i] ?? 0));
  }
  const toggleFold = () => {
    if (!foldOpen && waiting) setReadEarly(true);
    setFoldOpen(!foldOpen);
  };
  const shown: Shown = (sentence) => {
    const words = statementWords.get(sentence);
    return words === undefined || words >= wordCount(sentence.text) ? null : words;
  };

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
  // The progress lines stay until the first word shows, so the card is never empty between them.
  const working = stillWorking(view) || (run === 'statements' && !view.summaryPlanned && total > 0 && revealed === 0);
  const stage = currentStage(view);
  const live = view.phase === 'waiting' && !working && !revealing && !waiting;
  const finished = view.phase === 'done' && !revealing;
  const body = view.sentences.length > 0 && <Body view={view} lang={replyLang} shown={shown} />;
  return (
    <div className="answer" aria-busy={view.phase === 'waiting' || revealing}>
      {view.mantras.length > 0 && <Mantras mantras={view.mantras} />}
      {working && <Progress stages={view.stages} />}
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
      {summary !== null && (
        <Summary summary={summary} words={shownWords} lang={langTag(summary.language) ?? replyLang} done={!revealing} />
      )}
      {waiting && <SummaryPending view={view} />}
      {summary !== null || waiting ? (
        <Statements count={view.sentences.length} open={foldOpen} onToggle={toggleFold}>
          {body}
        </Statements>
      ) : (
        body
      )}
      {live && (
        <p className="live" aria-hidden="true">
          <span className="spinner" />
          {stage !== null ? stageText(stage) : t('stage.unknown')}
        </p>
      )}
      {view.fixedText !== null && !lineOnTop && !revealing && (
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
      {view.related.length > 0 && !revealing && !waiting && <Related references={view.related} onAsk={onAsk} />}
      {!revealing && <Actions view={view} onDetailed={onDetailed} onReport={onReport} />}
      <Announcement view={view} summary={summary} finished={finished} lang={replyLang} />
    </div>
  );
}

/** Said once to a screen reader when the answer has ended and every word shows: that it is
 *  ready, and its lead text, the summary or a fixed reply. The card itself is no live region,
 *  so the words that come one by one are not read out one by one. */
function Announcement({
  view,
  summary,
  finished,
  lang,
}: {
  view: AnswerView;
  summary: SummaryData | null;
  finished: boolean;
  lang: string | undefined;
}) {
  const t = useT();
  const lead =
    summary !== null
      ? summary.sentences.map((s) => s.text).join(' ')
      : view.sentences.length === 0
        ? (view.clarify?.question ?? view.fixedText ?? '')
        : '';
  return (
    <p className="visually-hidden" role="status">
      {finished && (
        <>
          {t('ui.answer_ready')}
          {lead !== '' && <span lang={lang}> {lead}</span>}
        </>
      )}
    </p>
  );
}

function Spinner() {
  return <span className="spinner" aria-hidden="true" />;
}

function Progress({ stages }: { stages: StageLine[] }) {
  const t = useT();
  const stageText = useStageText();
  const seconds = useSeconds(true);
  return (
    <div className="progress-box">
      <ul className="progress">
        {stages.length === 0 && (
          <li className="current">
            <Spinner />
            {t('ui.sending')}
          </li>
        )}
        {stages.map((line) => (
          <li key={line.stage} className={line.status === 'start' ? 'current' : 'finished'}>
            {line.status === 'start' ? <Spinner /> : <span className="tick" aria-hidden="true" />}
            {stageText(line)}
          </li>
        ))}
      </ul>
      {seconds >= 3 && (
        <p className="elapsed" aria-hidden="true">
          {t('ui.seconds', { count: seconds })}
        </p>
      )}
      <span className="progress-bar" aria-hidden="true" />
    </div>
  );
}

/** The summary on top (X8.2): its sentences as one paragraph, revealed word by word, and under
 *  it one fixed line made by code that says what it is. */
function Summary({
  summary,
  words,
  lang,
  done,
}: {
  summary: SummaryData;
  words: number[];
  lang: string | undefined;
  done: boolean;
}) {
  const t = useT();
  const parts = summary.sentences
    .map((sentence, i) => ({ text: sentence.text, shown: words[i] ?? 0, total: wordCount(sentence.text) }))
    .filter((part) => part.shown > 0);
  return (
    <section className="summary" aria-label={t('ui.summary')}>
      <p className="summary-text" lang={lang}>
        {parts.map((part, i) => (
          <span key={i}>
            {i > 0 && ' '}
            {part.shown >= part.total ? part.text : firstWords(part.text, part.shown)}
          </span>
        ))}
        {!done && <span className="caret" aria-hidden="true" />}
      </p>
      {done && <p className="summary-note">{t('ui.summary_note')}</p>}
    </section>
  );
}

/** While the summary the server planned is awaited: what runs now, and once every statement is in,
 *  that the answer itself is ready and can be read in the fold below. */
function SummaryPending({ view }: { view: AnswerView }) {
  const t = useT();
  const stageText = useStageText();
  // Between two stages none runs: the last one stays, rather than a bare "Working".
  const stage = currentStage(view) ?? view.stages.at(-1) ?? null;
  const ready = answerReady(view);
  return (
    <div className="summary-pending">
      <Spinner />
      <div className="pending-words">
        <p className="pending-title">{ready ? t('ui.summary_pending') : stage !== null ? stageText(stage) : t('stage.unknown')}</p>
        {ready && <p className="pending-hint">{t('ui.summary_pending_hint')}</p>}
        {ready && <PendingTime />}
      </div>
    </div>
  );
}

/** How long the summary has been awaited since every statement came in: a moving bar, and the
 *  seconds from 3 on. A deep answer's summary can take some 14 s, and under reduced motion the bar
 *  and the spinner stand still, so the count is what shows that the page has not stopped. */
function PendingTime() {
  const t = useT();
  const seconds = useSeconds(true);
  return (
    <div className="pending-time" aria-hidden="true">
      <span className="progress-bar" />
      {seconds >= 3 && <span className="elapsed">{t('ui.seconds', { count: seconds })}</span>}
    </div>
  );
}

/** The statements under a summary: "who said what", closed at first, opened by a tap. Its count
 *  grows while the statements collect for a summary still to come. */
function Statements({
  count,
  open,
  onToggle,
  children,
}: {
  count: number;
  open: boolean;
  onToggle: () => void;
  children: ReactNode;
}) {
  const t = useT();
  const id = useId();
  return (
    <section className="statements">
      <button type="button" className="fold" aria-expanded={open} aria-controls={id} onClick={onToggle}>
        <span className="fold-label">{t('ui.who_said_what')}</span>
        <span className="fold-count">{t('ui.statements', { count })}</span>
        <svg className="chevron" viewBox="0 0 16 16" aria-hidden="true" focusable="false">
          <path d="M4 6l4 4 4-4" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </button>
      <div className="fold-body" id={id} hidden={!open}>
        {children}
      </div>
    </section>
  );
}

function Body({ view, lang, shown }: { view: AnswerView; lang: string | undefined; shown: Shown }) {
  const parts = new Map(view.parts.map((part) => [part.number, part.question]));
  let shownPart: number | null = null;
  const blocks = commentatorBlocks(inPlanOrder(view.sentences))
    .map((block) => ({ ...block, sentences: block.sentences.filter((sentence) => shown(sentence) !== 0) }))
    .filter((block) => block.sentences.length > 0);
  return (
    <div className="body" lang={lang}>
      {blocks.map((block, index) => {
        const heading = block.part !== null && block.part !== shownPart ? parts.get(block.part) : undefined;
        shownPart = block.part;
        return (
          <div key={index}>
            {heading !== undefined && <h3 className="part">{heading}</h3>}
            <div className="block">
              {block.sentences.map((sentence, i) => (
                <SentenceLine key={i} sentence={sentence} numbers={view.numbers} words={shown(sentence)} />
              ))}
            </div>
          </div>
        );
      })}
    </div>
  );
}

function SentenceLine({
  sentence,
  numbers,
  words,
}: {
  sentence: ShownSentence;
  numbers: Record<string, number>;
  words: number | null; // null: the whole sentence
}) {
  const t = useT();
  const [open, setOpen] = useState(false);
  if (words !== null) {
    // Still being revealed: its words so far, and its markers once it is whole.
    return (
      <p className="sentence">
        {firstWords(sentence.text, words)}
        <span className="caret" aria-hidden="true" />
      </p>
    );
  }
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
