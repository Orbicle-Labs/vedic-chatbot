// The review API and the numbers endpoint, as agreed with session D on #101.

import type { Decision, MantraLine, PartData, Reference } from '../stream/events.ts';

export type ItemKind = 'draft' | 'reported' | 'approved' | 'retired';
export const ITEM_KINDS: readonly ItemKind[] = ['draft', 'reported', 'approved', 'retired'];

export interface ItemSummary {
  id: string; // an answer ID, or for a reported answer its request ID
  kind: ItemKind;
  question: string;
  language: string | null;
  decision: Decision | null;
  created_at: string;
  reports: number;
  status: ItemKind;
  has_answer?: boolean; // false: asked before the shown answer was stored (D's note on #101)
  unservable?: string | null; // see ItemDetail
}

export interface ItemList {
  items: ItemSummary[];
  next_cursor: string | null;
}

export interface ReviewSentence {
  text: string;
  part: number | null;
  works: string[];
  citations: { passage_id: string; cited_text: string }[];
}

export interface ReviewPassage {
  passage_id: string;
  reference: Reference;
  text: string; // the stored passage, whole: library text, shown only on the admin screen
}

export interface ReportRow {
  kind: string;
  note: string | null;
  created_at: string;
}

export interface HistoryRow {
  action: string;
  by: string; // the reviewer's label, never an address
  at: string;
  note: string | null;
}

export interface ItemDetail {
  id: string;
  kind: ItemKind;
  status: ItemKind;
  question: string;
  language: string | null;
  decision: Decision | null;
  created_at: string;
  parts: PartData[];
  sentences: ReviewSentence[];
  references: Reference[];
  reference_numbers: Record<string, number>;
  passages: ReviewPassage[];
  related: Reference[];
  reports: ReportRow[];
  history: HistoryRow[];
  approved_answer_id: string | null;
  // The fixed reply the visitor saw (D, d4641c9): alone when no sentence was shown, or a partial
  // answer's notice below its sentences.
  fixed_text?: string | null;
  // The mantra line the visitor saw above the answer (D's a9381a3, M1). An approved answer is
  // served with it, as the page first drew it (C's choice on #285). Absent before M1.
  mantras?: MantraLine[];
  // Why an approved answer is not served to visitors (D, audit 2.1): a code such as
  // citation_unnumbered, or unreadable:<Class> for a stored row that could not be read. Null or
  // absent when the answer is served, or when the item is not approved.
  unservable?: string | null;
}

export interface DayRow {
  date: string; // YYYY-MM-DD
  questions: number;
  usd: number;
  declined: number;
  answered: number;
  partial: number;
  other: number;
}

export interface StageRow {
  stage: string;
  count: number;
  p50: number;
  p90: number;
}

export interface DecisionRow {
  decision: string;
  count: number;
  share: number;
}

export interface Numbers {
  generated_at: string;
  days: number;
  per_day: DayRow[];
  stage_ms: StageRow[];
  decisions: DecisionRow[];
  top_questions?: { min_count: number; items: { question: string; count: number }[] };
}
