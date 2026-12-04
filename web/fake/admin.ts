// The fake review API and numbers endpoint, in the shapes agreed with session D on #101.
// Invented text only: the answers are D's recorded invented streams, the passages are made up.

import type { IncomingMessage, ServerResponse } from 'node:http';

import { ITEM_KINDS } from '../src/admin/types.ts';
import type { ItemDetail, ItemKind, ItemSummary, Numbers, ReportRow } from '../src/admin/types.ts';
import { foldEvents } from '../src/stream/answer.ts';
import { toStreamEvent } from '../src/stream/events.ts';
import type { StreamEvent } from '../src/stream/events.ts';
import { jsonObject, readBody, sendJson } from './http.ts';
import type { Streams } from './replay.ts';

export const FAKE_ADMIN_TOKEN = 'fake-admin-token';
export const FAKE_REVIEWER = 'Invented reviewer';
const MAX_TEXT = 500;
const TODAY = '2026-11-30';

interface Stored {
  detail: ItemDetail;
  hasAnswer: boolean;
}

export type AdminStore = Map<string, Stored>;

function folded(streams: Streams, name: string) {
  const events = (streams.get(name) ?? [])
    .map((recorded) => toStreamEvent(recorded.event, JSON.stringify(recorded.data)))
    .filter((event): event is StreamEvent => event !== null);
  return foldEvents(events);
}

function item(
  streams: Streams,
  id: string,
  kind: ItemKind,
  question: string,
  stream: string | null,
  createdAt: string,
  reports: ReportRow[] = [],
): Stored {
  const view = stream === null ? null : folded(streams, stream);
  const passages = Object.entries(view?.numbers ?? {}).flatMap(([passageId, number]) => {
    const reference = view?.references[number - 1];
    return reference === undefined
      ? []
      : [{ passage_id: passageId, reference, text: `Invented stored passage ${passageId}. Its lamp, river and dawn are all made up for the tests.` }];
  });
  return {
    hasAnswer: view !== null,
    detail: {
      id,
      kind,
      status: kind,
      question,
      language: view?.language ?? 'en',
      decision: view?.decision ?? null,
      created_at: createdAt,
      parts: view?.parts ?? [],
      sentences: (view?.sentences ?? []).map((s) => ({
        text: s.text,
        part: s.part,
        works: s.works,
        citations: s.citations.map((c) => ({ passage_id: c.passage_id, cited_text: c.cited_text })),
      })),
      references: view?.references ?? [],
      reference_numbers: view?.numbers ?? {},
      passages,
      related: view?.related ?? [],
      reports,
      history: kind === 'retired' ? [{ action: 'retired', by: FAKE_REVIEWER, at: '2026-11-28T09:00:00Z', note: 'An invented reason.' }] : [],
      approved_answer_id: kind === 'approved' || kind === 'retired' ? id : null, // its own ID, as D's
      fixed_text: view?.fixedText ?? null,
      mantras: view?.mantras ?? [], // the mantra line the visitor saw, as D's detail sends it (M1)
    },
  };
}

/** A fresh invented store: two drafts, two reported answers (one from before answers were kept),
 *  one approved and one retired answer. */
export function createAdminStore(streams: Streams): AdminStore {
  const rows: Stored[] = [
    item(streams, 'draft-invented-deep', 'draft', 'What do the invented texts say about the lamp and the river?', 'deep', '2026-11-30T08:00:00Z'),
    item(streams, 'draft-invented-lamp', 'draft', 'When is the invented lamp lit?', 'answer', '2026-11-29T08:00:00Z'),
    item(streams, 'reqinventedreported1', 'reported', 'Why does the invented river wake?', 'partial', '2026-11-30T09:30:00Z', [
      { kind: 'wrong', note: 'An invented note: the second point is missing.', created_at: '2026-11-30T09:35:00Z' },
      { kind: 'unclear', note: null, created_at: '2026-11-30T10:00:00Z' },
    ]),
    item(streams, 'reqinventedreportedold', 'reported', 'An invented question asked before answers were kept', null, '2026-11-27T07:00:00Z', [
      { kind: 'other', note: null, created_at: '2026-11-27T07:05:00Z' },
    ]),
    item(streams, 'approved-invented-1', 'approved', 'Who lights the invented lamp?', 'approved', '2026-11-26T12:00:00Z'),
    item(streams, 'approved-invented-old', 'retired', 'An invented question that was retired', 'answer', '2026-11-20T12:00:00Z'),
  ];
  return new Map(rows.map((row) => [row.detail.id, row]));
}

function summary(stored: Stored): ItemSummary {
  const d = stored.detail;
  return {
    id: d.id,
    kind: d.kind,
    question: d.question,
    language: d.language,
    decision: d.decision,
    created_at: d.created_at,
    reports: d.reports.length,
    status: d.status,
    has_answer: stored.hasAnswer,
  };
}

function addDays(date: string, days: number): string {
  const day = new Date(`${date}T00:00:00Z`);
  day.setUTCDate(day.getUTCDate() + days);
  return day.toISOString().slice(0, 10);
}

/** Invented numbers for `days` days up to the fake's today. */
export function fakeNumbers(days: number): Numbers {
  const perDay = Array.from({ length: days }, (_, k) => {
    const i = days - 1 - k; // days before today
    const questions = 20 + ((i * 7) % 23);
    const declined = Math.round(questions * (0.1 + (i % 5) * 0.03));
    const partial = Math.round(questions * 0.05);
    const other = i % 3 === 0 ? 1 : 0;
    return {
      date: addDays(TODAY, -i),
      questions,
      usd: Math.round((questions * 0.021 + (i % 4) * 0.05) * 100) / 100,
      declined,
      answered: questions - declined - partial - other,
      partial,
      other,
    };
  });
  const total = perDay.reduce((sum, d) => sum + d.questions, 0);
  // As D's API (455ab95): a decline whose writer was cut off counts under the day's "other"
  // and has its own decision code, so it never enters the share of declines.
  const sums = { answered: 0, partial: 0, declined: 0, writer_cut_off: 0, other: 0 };
  perDay.forEach((d, k) => {
    const cut = (days - 1 - k) % 6 === 0 ? d.other : 0;
    sums.answered += d.answered;
    sums.partial += d.partial;
    sums.declined += d.declined;
    sums.writer_cut_off += cut;
    sums.other += d.other - cut;
  });
  return {
    generated_at: `${TODAY}T12:00:00Z`,
    days,
    per_day: perDay,
    stage_ms: [
      { stage: 'understand', count: total, p50: 420, p90: 800 },
      { stage: 'search', count: total, p50: 610, p90: 1200 },
      { stage: 'select', count: total, p50: 900, p90: 1700 },
      { stage: 'write', count: total, p50: 1300, p90: 2600 },
      { stage: 'check', count: total, p50: 2100, p90: 4000 },
    ],
    decisions: Object.entries(sums).map(([decision, count]) => ({
      decision,
      count,
      share: total > 0 ? Math.round((count / total) * 1000) / 1000 : 0,
    })),
    top_questions: {
      min_count: 3,
      items: [
        { question: 'When is the invented lamp lit?', count: 7 },
        { question: 'Why does the invented river wake?', count: 4 },
        { question: 'What is an invented offering?', count: 3 },
      ],
    },
  };
}

function refuse(res: ServerResponse, status: number, key: string): void {
  sendJson(res, status, { message_key: key });
}

// D's guessing guard (vedic.guard.admin): after 10 wrong tokens from one address in 10 minutes,
// that address gets 429 until the window has passed, even with the right token.
const FAILURES_PER_WINDOW = 10;
const WINDOW_MS = 10 * 60 * 1000;
const failures = new WeakMap<AdminStore, Map<string, number[]>>();

function recentFailures(store: AdminStore, address: string, now: number): number[] {
  let byAddress = failures.get(store);
  if (byAddress === undefined) {
    byAddress = new Map();
    failures.set(store, byAddress);
  }
  const recent = (byAddress.get(address) ?? []).filter((t) => now - t < WINDOW_MS);
  byAddress.set(address, recent);
  return recent;
}

/** The action's change, as D's store makes it (#101). A draft or an approved answer keeps its ID
 *  and its kind follows its status. A reported answer keeps `kind: "reported"`; approving it
 *  stores a new approved answer with its own ID. Either action handles its reports, so it leaves
 *  the reported list. (D's store also retires the approved answer a reported one was served
 *  from; no invented item here was served from one.) */
function act(store: AdminStore, stored: Stored, action: 'approve' | 'retire', text: unknown): ItemDetail {
  const id = stored.detail.id;
  const next: ItemKind = action === 'approve' ? 'approved' : 'retired';
  const entry = {
    action: next,
    by: FAKE_REVIEWER,
    at: new Date().toISOString(),
    note: typeof text === 'string' && text.trim() !== '' ? text.trim() : null,
  };
  const history = [...stored.detail.history, entry];
  if (stored.detail.kind !== 'reported') {
    stored.detail = { ...stored.detail, kind: next, status: next, approved_answer_id: id, history };
    return stored.detail;
  }
  let approvedId = stored.detail.approved_answer_id;
  if (action === 'approve') {
    approvedId = `${id}-approved`;
    store.set(approvedId, {
      hasAnswer: true,
      detail: { ...stored.detail, id: approvedId, kind: 'approved', status: 'approved', approved_answer_id: approvedId, history },
    });
  }
  stored.detail = { ...stored.detail, status: next, approved_answer_id: approvedId, history };
  return stored.detail;
}

/** Handles /v1/review/* and /v1/ops/numbers. Returns false for any other path. */
export async function handleAdmin(req: IncomingMessage, res: ServerResponse, store: AdminStore): Promise<boolean> {
  const url = new URL(req.url ?? '/', 'http://fake');
  const isReview = url.pathname.startsWith('/v1/review/');
  const isNumbers = url.pathname === '/v1/ops/numbers';
  if (!isReview && !isNumbers) {
    return false;
  }
  const now = Date.now();
  const recent = recentFailures(store, req.socket.remoteAddress ?? 'unknown', now);
  if (recent.length >= FAILURES_PER_WINDOW) {
    refuse(res, 429, 'admin.too_many');
    return true;
  }
  if (req.headers.authorization !== `Bearer ${FAKE_ADMIN_TOKEN}`) {
    recent.push(now);
    refuse(res, 401, 'admin.unauthorized');
    return true;
  }
  if (isNumbers && req.method === 'GET') {
    const days = Number(url.searchParams.get('days') ?? '14');
    if (!Number.isInteger(days) || days < 1 || days > 90) {
      refuse(res, 422, 'admin.bad_request');
    } else {
      sendJson(res, 200, fakeNumbers(days));
    }
    return true;
  }
  const parts = url.pathname.split('/').slice(3); // after /v1/review/
  if (req.method === 'GET' && parts.length === 1 && parts[0] === 'items') {
    const kind = url.searchParams.get('kind') ?? '';
    if (!(ITEM_KINDS as readonly string[]).includes(kind)) {
      refuse(res, 422, 'admin.bad_request');
      return true;
    }
    const limit = Math.min(50, Math.max(1, Number(url.searchParams.get('limit') ?? '50') || 50));
    const offset = Number(url.searchParams.get('cursor') ?? '0') || 0;
    const all = [...store.values()]
      .filter((row) => row.detail.kind === kind && row.detail.status === kind) // a handled report leaves its list
      .sort((a, b) => b.detail.created_at.localeCompare(a.detail.created_at));
    const page = all.slice(offset, offset + limit);
    sendJson(res, 200, {
      items: page.map(summary),
      next_cursor: offset + limit < all.length ? String(offset + limit) : null,
    });
    return true;
  }
  const id = decodeURIComponent(parts[1] ?? '');
  const stored = parts[0] === 'items' ? store.get(id) : undefined;
  if (stored === undefined) {
    refuse(res, 404, 'admin.not_found');
    return true;
  }
  if (req.method === 'GET' && parts.length === 2) {
    sendJson(res, 200, stored.detail);
    return true;
  }
  const action = parts[2];
  if (req.method !== 'POST' || parts.length !== 3 || (action !== 'approve' && action !== 'retire')) {
    refuse(res, 404, 'admin.not_found');
    return true;
  }
  const body = jsonObject(await readBody(req), true);
  const field = action === 'approve' ? 'note' : 'reason';
  const text = body?.[field];
  const ok =
    body !== null &&
    Object.keys(body).every((key) => key === field) &&
    (text === undefined ? action === 'approve' : typeof text === 'string' && text.length <= MAX_TEXT) &&
    (action === 'approve' || (typeof text === 'string' && text.trim() !== ''));
  if (!ok) {
    refuse(res, 422, 'admin.bad_request');
    return true;
  }
  const status = stored.detail.status;
  const allowed = action === 'approve' ? status === 'draft' || status === 'reported' : status !== 'retired';
  if (!allowed || (action === 'approve' && !stored.hasAnswer)) {
    refuse(res, 409, 'admin.wrong_status');
    return true;
  }
  sendJson(res, 200, act(store, stored, action, text));
  return true;
}
