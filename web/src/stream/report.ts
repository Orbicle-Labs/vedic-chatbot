// "Report this answer": POST /v1/report with the answer's request ID (ANSWER_LAYOUT: every answer
// has a report button). The kinds are those session D stores in ops.feedback.

import { KEY_GENERIC, KEY_NETWORK } from './events.ts';

export const REPORT_KINDS = ['wrong', 'unclear', 'offensive', 'other'] as const;
export type ReportKind = (typeof REPORT_KINDS)[number];
export const MAX_NOTE_CHARS = 500;

export interface ReportInput {
  requestId: string;
  kind: ReportKind;
  note: string; // optional words from the reader; empty sends none
  sessionId: string | null;
}

export interface ReportOptions {
  base?: string;
  fetchFn?: typeof fetch;
}

/** Send one report. Returns null when it was stored, or the message key of what went wrong. */
export async function report(input: ReportInput, options: ReportOptions = {}): Promise<string | null> {
  const fetchFn = options.fetchFn ?? fetch;
  const body: Record<string, string> = { request_id: input.requestId, kind: input.kind };
  const note = input.note.trim().slice(0, MAX_NOTE_CHARS);
  if (note !== '') {
    body.note = note;
  }
  if (input.sessionId !== null) {
    body.session_id = input.sessionId;
  }
  let response: Response;
  try {
    response = await fetchFn(`${options.base ?? ''}/v1/report`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
  } catch {
    return KEY_NETWORK;
  }
  if (response.ok) {
    return null;
  }
  try {
    const answer: unknown = await response.json();
    if (typeof answer === 'object' && answer !== null && 'message_key' in answer) {
      const key = (answer as { message_key: unknown }).message_key;
      if (typeof key === 'string' && key !== '') {
        return key;
      }
    }
  } catch {
    // not JSON
  }
  return KEY_GENERIC;
}
