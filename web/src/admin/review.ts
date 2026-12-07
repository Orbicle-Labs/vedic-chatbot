// The review screen's rules, with no package, so Node tests them.

import { EMPTY_VIEW } from '../stream/answer.ts';
import type { AnswerView } from '../stream/answer.ts';
import type { ItemDetail, ItemKind, ItemSummary, Numbers } from './types.ts';

export const MAX_NOTE_CHARS = 500; // approve's note and retire's reason (#101)

/** What the committee may do with an item in each status (#101). */
export function actionsFor(status: ItemKind): { approve: boolean; retire: boolean } {
  switch (status) {
    case 'draft':
    case 'reported':
      return { approve: true, retire: true };
    case 'approved':
      return { approve: false, retire: true };
    case 'retired':
      return { approve: false, retire: false };
  }
}

/** A reason to retire is required; a note to approve is not. Both are at most 500 characters. */
export function canSubmit(action: 'approve' | 'retire', text: string): boolean {
  const length = text.trim().length;
  return length <= MAX_NOTE_CHARS && (action === 'approve' || length > 0);
}

/** Why an approved answer is not served to visitors, or null when it is (audit 2.1). */
export function notServed(item: Pick<ItemSummary, 'unservable'>): string | null {
  const why = item.unservable;
  return typeof why === 'string' && why !== '' ? why : null;
}

/** The item's answer as the chat page draws one, so the screen reuses the page's answer card. A
 *  partial answer's notice stays in the view, but the card draws it no more, on the chat page or
 *  here (D-79, X8.5): the committee sees what visitors see, and the item's line says `partial`. */
export function itemToView(item: ItemDetail): AnswerView {
  return {
    ...EMPTY_VIEW,
    phase: 'done',
    requestId: item.id,
    parts: item.parts,
    sentences: item.sentences.map((sentence) => ({
      text: sentence.text,
      works: sentence.works,
      part: sentence.part,
      citations: sentence.citations.map((c) => ({ ...c, start_block: 0, end_block: 0 })),
    })),
    references: item.references,
    related: item.related,
    numbers: item.reference_numbers,
    decision: item.decision,
    language: item.language,
    approvedAnswerId: item.approved_answer_id,
    fixedText: item.fixed_text ?? null,
    mantras: item.mantras ?? [], // the mantra line, served with an approved answer as first drawn
  };
}

/** The cited passages in the order of their reference numbers, each with its number. */
export function numberedPassages(item: ItemDetail): { number: number | null; passage: ItemDetail['passages'][number] }[] {
  return item.passages
    .map((passage) => ({ number: item.reference_numbers[passage.passage_id] ?? null, passage }))
    .sort((a, b) => (a.number ?? Number.MAX_SAFE_INTEGER) - (b.number ?? Number.MAX_SAFE_INTEGER));
}

export interface DaySummary {
  date: string;
  questions: number;
  usd: number;
  declineShare: number | null; // null on a day with no question
}

export interface NumbersSummary {
  days: DaySummary[];
  totalQuestions: number;
  totalUsd: number;
  declineShare: number | null;
  maxUsd: number;
}

/** The page of numbers' sums, from the endpoint's rows. */
export function summarise(numbers: Numbers): NumbersSummary {
  const days = numbers.per_day.map((day) => ({
    date: day.date,
    questions: day.questions,
    usd: day.usd,
    declineShare: day.questions > 0 ? day.declined / day.questions : null,
  }));
  const totalQuestions = numbers.per_day.reduce((sum, day) => sum + day.questions, 0);
  const totalDeclined = numbers.per_day.reduce((sum, day) => sum + day.declined, 0);
  return {
    days,
    totalQuestions,
    totalUsd: numbers.per_day.reduce((sum, day) => sum + day.usd, 0),
    declineShare: totalQuestions > 0 ? totalDeclined / totalQuestions : null,
    maxUsd: Math.max(0, ...numbers.per_day.map((day) => day.usd)),
  };
}

/** The chart's day after a key, for the keyboard: Left and Right move one day, Home and End go
 *  to the first and the last. The first arrow from no day lands on the last, the newest. Null
 *  for any other key, or when there is no day, so the key keeps its usual meaning. */
export function stepDay(active: number | null, key: string, count: number): number | null {
  if (count <= 0) return null;
  const last = count - 1;
  switch (key) {
    case 'ArrowLeft':
      return active === null ? last : Math.max(0, active - 1);
    case 'ArrowRight':
      return active === null ? last : Math.min(last, active + 1);
    case 'Home':
      return 0;
    case 'End':
      return last;
    default:
      return null;
  }
}
