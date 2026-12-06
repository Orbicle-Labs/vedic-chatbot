// The events of POST /v1/ask, as src/vedic/api/stream.py lets them through (ARCHITECTURE 6.5).
// Each server-sent event is `event: <kind>` and one line of JSON `data`.
// This file needs no package, so Node runs it in the tests as it is.

export type StageStatus = 'start' | 'done' | 'error';

export interface StageData {
  request_id: string;
  stage: string;
  status: StageStatus;
  message_key: string | null; // the page turns it into text in the user's language
  elapsed_ms: number | null;
  count: number | null; // set on a stage's done event, such as the passages found
  // On the request's first stage event when the server's summary switch is on (X8.2, D-78): a
  // summary may follow the statements, so the page collects them in the fold until it comes.
  summary_planned?: boolean;
}

export interface ClarifyData {
  question: string;
  options: string[];
}

export interface Citation {
  passage_id: string;
  cited_text: string;
  start_block: number;
  end_block: number;
}

export type Support = 'supported' | 'partly' | 'not_supported' | 'not_checked';

export interface Sentence {
  text: string;
  citations: Citation[];
  checks: { id_ok: boolean; span_ok: boolean; support: Support };
}

export interface SentenceData {
  sentence: Sentence;
  works: string[]; // the works it cites, in order; a new commentator block starts when they change
}

// Built by code from IDs (rule 5). The page shows `display` as it is and never builds one.
export interface Reference {
  mantra_id: string;
  work_id: string | null;
  display: string;
}

export interface ReferencesData {
  references: Reference[]; // numbered from 1 in this order
  related: Reference[]; // related mantras: never sources, never numbered
  reference_numbers: Record<string, number>; // passage_id -> n, for the marker [n]
}

// The mantras a question names, shown above its answer exactly as stored (#137, D-70): the
// accented text, or the plain text for the Yajurveda. Session C sends them once, after the
// question is understood and before any sentence, passage or list: up to 3, in the order named.
export interface MantraLine {
  mantra_id: string;
  display: string; // the mantra's reference, built by code (rule 5)
  text: string; // as stored, NFC; it may hold a font's private-use glyphs (#237)
}

export interface MantraData {
  mantras: MantraLine[];
}

// The summary that stands on top of an answer (X8.2, D-78): a few sentences that sum up the
// answer's checked statements. It comes after the last `sentence` and before `done`. `rests_on`
// holds the 1-based positions of the statements each summary sentence rests on, numbered in the
// order their `sentence` events came. A stage `summary` (start, done) comes before it, and `done`
// right after it carries the reply's language. As C's 0dd326b and D's f0179f4 send it.
export interface SummarySentence {
  text: string;
  rests_on: number[];
}

export interface SummaryData {
  request_id: string;
  sentences: SummarySentence[];
  language?: string | null; // not sent today: the reply's language comes with `done`
}

export interface PartData {
  number: number;
  question: string; // the part's sub-question, a heading above its sentences
}

export interface ShownPassage {
  passage_id: string;
  mantra_id: string;
  work_id: string;
  text: string;
  reference: Reference;
}

export interface PassagesData {
  passages: ShownPassage[];
}

export type ListKind = 'deity' | 'seer' | 'metre' | 'word';

export interface ListRow {
  name: string; // as the library stores it (D-58)
  count: number;
  references: Reference[]; // the first mantras of the name; count may be larger
}

export interface ListData {
  kind: ListKind;
  total: number;
  rows: ListRow[];
  complete: boolean; // false where D-59 leaves mantras out; the reply text says so
}

export type Decision = 'answered' | 'partial' | 'declined' | 'approved' | 'clarify' | 'blocked';

export interface DoneData {
  request_id: string;
  decision: Decision | null;
  language: string | null;
  approved_answer_id: string | null;
  fixed_text: string | null; // the fixed reply chosen by code, shown as given
  // An approved answer's own decision, the one it was approved with (audit 2.1). A partial one's
  // fixed_text is its partial notice, drawn below its sentences beside the committee's mark.
  original_decision?: 'answered' | 'partial';
  // The reply's script when it is not its language's usual one, such as Latn for Hindi typed in
  // Roman letters (audit 2.4): the answer is then tagged hi-Latn, not hi.
  script?: string;
}

export interface ErrorData {
  request_id: string;
  fixed_text: string | null;
  message_key?: string; // present when there is no fixed text
}

export type StreamEvent =
  | { event: 'stage'; data: StageData }
  | { event: 'clarify'; data: ClarifyData }
  | { event: 'mantra'; data: MantraData }
  | { event: 'sentence'; data: SentenceData }
  | { event: 'part'; data: PartData }
  | { event: 'references'; data: ReferencesData }
  | { event: 'passages'; data: PassagesData }
  | { event: 'list'; data: ListData }
  | { event: 'summary'; data: SummaryData }
  | { event: 'done'; data: DoneData }
  | { event: 'error'; data: ErrorData };

export type EventKind = StreamEvent['event'];

export const EVENT_KINDS: readonly EventKind[] = [
  'stage',
  'clarify',
  'mantra',
  'sentence',
  'part',
  'references',
  'passages',
  'list',
  'summary',
  'done',
  'error',
];

// The page's own message keys, beside the API's (error.generic, mode.off, limits.*).
export const KEY_GENERIC = 'error.generic';
export const KEY_NETWORK = 'error.network';

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function isKind(kind: string): kind is EventKind {
  return (EVENT_KINDS as readonly string[]).includes(kind);
}

/** One event from its kind and its JSON text, or null for a kind the page does not know. */
export function toStreamEvent(kind: string, json: string): StreamEvent | null {
  if (!isKind(kind)) {
    return null; // a newer server may send more kinds: skip them
  }
  let data: unknown;
  try {
    data = JSON.parse(json);
  } catch {
    return null;
  }
  if (!isObject(data)) {
    return null;
  }
  // The fields of `data` are trusted as the API's stream module writes them (stream.py).
  return { event: kind, data } as unknown as StreamEvent;
}

/** The error event the page makes itself, for a failure outside the stream. */
export function pageError(messageKey: string, requestId = ''): StreamEvent {
  return {
    event: 'error',
    data: { request_id: requestId, fixed_text: null, message_key: messageKey },
  };
}
