// Words that appear one after another (X8.3, D-78). The arithmetic of the reveal, with no package,
// so Node tests it as it is. The card's hook (components/reveal.tsx) moves one cursor along it.
//
// Only checked text is ever revealed: the answer's statements (`sentence` events) and its summary
// (`summary`). The server's order is kept; the reveal only paces what has already arrived.

/** A pause between two steps of the reveal, in milliseconds. */
export const REVEAL_TICK_MS = 30;

/** Up to this many words waiting, the reveal shows one word a step: about 33 words a second. */
export const REVEAL_EASY_BACKLOG = 60;

/** How many words one step shows: one, or more when much text waits, so that a deep answer that
 *  arrives whole (D-73) is shown in a few seconds and the reveal never falls far behind. */
export function revealStep(backlog: number): number {
  return Math.max(1, Math.ceil(backlog / REVEAL_EASY_BACKLOG));
}

/** The number of words in a text: runs of letters between spaces. */
export function wordCount(text: string): number {
  const words = text.trim().split(/\s+/);
  return words[0] === '' ? 0 : words.length;
}

/** The text up to the end of its `count`-th word, with no space after it. */
export function firstWords(text: string, count: number): string {
  if (count <= 0) {
    return '';
  }
  let seen = 0;
  for (const match of text.matchAll(/\S+/g)) {
    seen += 1;
    if (seen === count) {
      return text.slice(0, (match.index ?? 0) + match[0].length);
    }
  }
  return text;
}

/** How many words of each text show when `revealed` words of their run have been revealed, the
 *  texts taken in reading order. */
export function wordsShown(counts: readonly number[], revealed: number): number[] {
  let left = Math.max(0, revealed);
  return counts.map((count) => {
    const shown = Math.min(count, left);
    left -= shown;
    return shown;
  });
}

export interface AnswerShown {
  statements: number[]; // words shown of each statement, in reading order
  summary: number[] | null; // of each summary sentence; null until the cursor reaches the summary
}

/** One cursor walks the statements first, then the summary under them (X8.4, D-79). The summary
 *  shows from the moment every statement is whole, first with no word, so its heading and caret
 *  stand under the last statement before its first word comes. */
export function statementsThenSummary(statements: readonly number[], summary: readonly number[], revealed: number): AnswerShown {
  const shown = wordsShown([...statements, ...summary], revealed);
  const statementTotal = statements.reduce((sum, n) => sum + n, 0);
  return {
    statements: shown.slice(0, statements.length),
    summary: revealed >= statementTotal ? shown.slice(statements.length) : null,
  };
}
