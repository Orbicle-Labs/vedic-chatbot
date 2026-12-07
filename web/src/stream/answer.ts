// What the page shows for one question, folded from the stream's events one at a time.
// A pure function with no package, so the tests run it on the recorded streams with Node alone.

import type {
  Citation,
  ClarifyData,
  Decision,
  ListData,
  MantraLine,
  PartData,
  Reference,
  ShownPassage,
  StageStatus,
  StreamEvent,
  SummaryData,
  SummarySentence,
} from './events.ts';
import { KEY_GENERIC } from './events.ts';

export interface StageLine {
  stage: string;
  messageKey: string | null;
  status: StageStatus;
  count: number | null;
}

export interface ShownSentence {
  text: string;
  citations: Citation[];
  works: string[];
  part: number | null; // the deep path's part it belongs to
}

export type Phase = 'waiting' | 'done' | 'error';

export interface AnswerView {
  phase: Phase;
  requestId: string | null;
  stages: StageLine[]; // in the order the stages started
  clarify: ClarifyData | null;
  mantras: MantraLine[]; // the mantra line above the answer (#137), as stored
  parts: PartData[];
  sentences: ShownSentence[];
  references: Reference[];
  related: Reference[];
  numbers: Record<string, number>; // passage_id -> n
  passages: ShownPassage[];
  list: ListData | null;
  summary: SummaryData | null; // the summary under the statements (X8.4), as the server sent it
  summaryPlanned: boolean; // the server said a summary may follow (summary_planned)
  decision: Decision | null;
  originalDecision: 'answered' | 'partial' | null; // an approved answer's own, the one it was approved with
  language: string | null;
  script: string | null; // set only when not the language's usual script, as Latn for Roman Hindi
  approvedAnswerId: string | null;
  fixedText: string | null; // shown exactly as given
  messageKey: string | null; // an error without a fixed text: the page's own text for it
}

export const EMPTY_VIEW: AnswerView = {
  phase: 'waiting',
  requestId: null,
  stages: [],
  clarify: null,
  mantras: [],
  parts: [],
  sentences: [],
  references: [],
  related: [],
  numbers: {},
  passages: [],
  list: null,
  summary: null,
  summaryPlanned: false,
  decision: null,
  originalDecision: null,
  language: null,
  script: null,
  approvedAnswerId: null,
  fixedText: null,
  messageKey: null,
};

/** Stages that are only a lookup of the committee's approved answers: they take a few
 *  milliseconds and tell the reader nothing, so they get no progress line. An approved answer
 *  shows its own mark when it is served (C's D-64 and the approved step). */
export const SILENT_STAGES: ReadonlySet<string> = new Set(['approved_exact', 'approved']);

function withStage(stages: StageLine[], next: StageLine): StageLine[] {
  const index = stages.findIndex((line) => line.stage === next.stage);
  if (index === -1) {
    return [...stages, next];
  }
  return stages.map((line, i) => (i === index ? next : line));
}

/** The view after one more event. The view passed in is never changed. */
export function foldEvent(view: AnswerView, event: StreamEvent): AnswerView {
  if (view.phase !== 'waiting') {
    return view; // done and error end the stream; anything later is ignored
  }
  switch (event.event) {
    case 'stage': {
      const { data } = event;
      const line: StageLine = {
        stage: data.stage,
        messageKey: data.message_key,
        status: data.status,
        count: data.count,
      };
      return {
        ...view,
        requestId: view.requestId ?? data.request_id,
        stages: SILENT_STAGES.has(line.stage) ? view.stages : withStage(view.stages, line),
        summaryPlanned: view.summaryPlanned || data.summary_planned === true,
      };
    }
    case 'clarify':
      return { ...view, clarify: event.data };
    case 'mantra':
      return { ...view, mantras: event.data.mantras };
    case 'part':
      return { ...view, parts: [...view.parts, event.data] };
    case 'sentence': {
      const last = view.parts.at(-1);
      const sentence: ShownSentence = {
        text: event.data.sentence.text,
        citations: event.data.sentence.citations,
        works: event.data.works,
        part: last === undefined ? null : last.number,
      };
      return { ...view, sentences: [...view.sentences, sentence] };
    }
    case 'references':
      return {
        ...view,
        references: event.data.references,
        related: event.data.related,
        numbers: event.data.reference_numbers,
      };
    case 'passages':
      return { ...view, passages: event.data.passages };
    case 'list':
      return { ...view, list: event.data };
    case 'summary': {
      const sentences = summarySentences(event.data);
      return sentences.length === 0 ? view : { ...view, summary: { ...event.data, sentences } };
    }
    case 'done':
      return {
        ...view,
        phase: 'done',
        requestId: event.data.request_id || view.requestId,
        decision: event.data.decision,
        originalDecision: event.data.original_decision ?? null,
        language: event.data.language,
        script: event.data.script ?? null,
        approvedAnswerId: event.data.approved_answer_id,
        fixedText: event.data.fixed_text,
      };
    case 'error':
      // An answer that ends in an error after sentences: the page clears what it showed.
      return {
        ...EMPTY_VIEW,
        phase: 'error',
        stages: view.stages,
        requestId: event.data.request_id || view.requestId,
        fixedText: event.data.fixed_text,
        messageKey: event.data.fixed_text === null ? (event.data.message_key ?? KEY_GENERIC) : null,
      };
  }
}

export function foldEvents(events: readonly StreamEvent[], view: AnswerView = EMPTY_VIEW): AnswerView {
  return events.reduce(foldEvent, view);
}

/** A summary's sentences that the page can show: each with text, its `rests_on` kept to whole
 *  numbers. The shape is new, so a malformed one is left out rather than drawn half. */
function summarySentences(data: SummaryData): SummarySentence[] {
  if (!Array.isArray(data.sentences)) {
    return [];
  }
  return data.sentences
    .filter((sentence) => typeof sentence?.text === 'string' && sentence.text.trim() !== '')
    .map((sentence) => ({
      text: sentence.text,
      rests_on: Array.isArray(sentence.rests_on) ? sentence.rests_on.filter((n) => Number.isInteger(n)) : [],
    }));
}

/** The summary to stand under the statements (X8.4), or null when the answer looks as before: a
 *  summary sums up statements, so it is shown only with statements, never with a list or passages. */
export function shownSummary(view: AnswerView): SummaryData | null {
  if (view.summary === null || view.sentences.length === 0 || view.list !== null || view.passages.length > 0) {
    return null;
  }
  return view.summary;
}

/** True while a summary the server said may come (`summary_planned`) is awaited under statements
 *  that are already shown (X8.4): the page then draws the wait where the summary will stand. When
 *  `done` comes with no summary, this turns false and nothing stands there. Without the server's
 *  word it is never true. */
export function waitsForSummary(view: AnswerView): boolean {
  return (
    view.summaryPlanned &&
    view.summary === null &&
    view.phase === 'waiting' &&
    view.sentences.length > 0 &&
    view.list === null &&
    view.passages.length === 0
  );
}

/** True once the server has started to write the summary: every statement is then in. */
export function summaryStarted(view: AnswerView): boolean {
  return view.stages.some((line) => line.stage === 'summary');
}

/** True once every statement is in, so the answer itself is ready while its summary is awaited:
 *  the references came (the server sends them after the last statement and before the summary
 *  stage, request 47ebdc60…, 6 Dec), or the summary is being written. */
export function answerReady(view: AnswerView): boolean {
  return view.references.length > 0 || summaryStarted(view);
}

/** The fixed line the chat page draws, or null. A partial answer's line is never drawn, nor an
 *  approved answer's that was partial (D-79, X8.5): its statements stand alone, while the stream and
 *  the record still carry the decision and the text. Every other fixed reply shows as given. */
export function shownFixedText(view: Pick<AnswerView, 'decision' | 'originalDecision' | 'fixedText'>): string | null {
  return view.decision === 'partial' || view.originalDecision === 'partial' ? null : view.fixedText;
}

/** The stage that runs now, for the live line under an answer that is still growing. */
export function currentStage(view: AnswerView): StageLine | null {
  return view.stages.findLast((line) => line.status === 'start') ?? null;
}

/** The reply's language tag: its language, and its script when the stream named one, as hi-Latn
 *  for Hindi in Roman letters, so it is read with the right voice and form (audit 2.4). */
export function replyTag(view: Pick<AnswerView, 'language' | 'script'>): string | null {
  if (view.language === null) {
    return null;
  }
  return view.script === null ? view.language : `${view.language}-${view.script}`;
}

/** The reference numbers to show after a sentence: one per reference it cites, in order. */
export function markers(sentence: ShownSentence, numbers: Record<string, number>): number[] {
  const found = sentence.citations
    .map((citation) => numbers[citation.passage_id])
    .filter((n): n is number => n !== undefined);
  return [...new Set(found)].sort((a, b) => a - b);
}

export interface CommentatorBlock {
  works: string[];
  part: number | null;
  sentences: ShownSentence[];
}

/** Sentences grouped as the page draws them: a new block when the cited works or the part change. */
/** A deep answer's sentences in plan order, by part number, each part's own sentences in the
 *  order they came (M2, agreed with C). Shown part by part, a part the gap round fills arrives
 *  after later parts: it is drawn in its place. A sentence with no part keeps its place first. */
export function inPlanOrder(sentences: readonly ShownSentence[]): ShownSentence[] {
  const rank = (sentence: ShownSentence) => sentence.part ?? Number.NEGATIVE_INFINITY;
  return [...sentences].sort((a, b) => rank(a) - rank(b)); // a stable sort keeps each part's order
}

export function commentatorBlocks(sentences: readonly ShownSentence[]): CommentatorBlock[] {
  const blocks: CommentatorBlock[] = [];
  for (const sentence of sentences) {
    const last = blocks.at(-1);
    const same =
      last !== undefined &&
      last.part === sentence.part &&
      last.works.length === sentence.works.length &&
      last.works.every((work, i) => work === sentence.works[i]);
    if (same) {
      last.sentences.push(sentence);
    } else {
      blocks.push({ works: sentence.works, part: sentence.part, sentences: [sentence] });
    }
  }
  return blocks;
}

/**
 * The "detailed answer" button: only under a finished normal answer, answered or partial, with
 * sentences and no parts. Never under a deep, approved, list, passages-only or fixed reply (agreed
 * with C). The pipeline itself sends only a specific question down the deep path.
 */
export function canAskDetailed(view: AnswerView): boolean {
  return (
    view.phase === 'done' &&
    (view.decision === 'answered' || view.decision === 'partial') &&
    view.sentences.length > 0 &&
    view.parts.length === 0 &&
    view.list === null &&
    view.passages.length === 0
  );
}

/** Every answer can be reported once it has ended and has a request ID, an error too. */
export function canReport(view: AnswerView): boolean {
  return view.phase !== 'waiting' && view.requestId !== null && view.requestId !== '';
}

/** True while the page should show progress lines: nothing of the answer has arrived yet. */
export function stillWorking(view: AnswerView): boolean {
  return (
    view.phase === 'waiting' &&
    view.sentences.length === 0 &&
    view.list === null &&
    view.passages.length === 0 &&
    view.clarify === null
  );
}
