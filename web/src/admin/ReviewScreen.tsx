// X2.1: list draft and reported answers (and the approved and retired ones), read one with its
// sources, approve it, retire it. The answer is drawn with the chat page's own answer card.
//
// For the keyboard: whatever replaces the control just used takes the focus. Opening an item
// focuses its question, Back focuses the item again (or the list's kind, if the item left the
// list), "Load more" focuses the first new item, and an action focuses what it says.

import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';

import { AnswerCard } from '../components/AnswerCard.tsx';
import { langTag } from '../strings.ts';
import { approveItem, getItem, listItems, retireItem } from './api.ts';
import type { Result } from './api.ts';
import { MAX_NOTE_CHARS, actionsFor, canSubmit, itemToView, notServed, numberedPassages } from './review.ts';
import { useAt, useCode, useRefusal, useUnservableName } from './lang.tsx';
import { moment } from './texts.ts';
import { ITEM_KINDS } from './types.ts';
import type { ItemDetail, ItemKind, ItemSummary } from './types.ts';

interface Props {
  token: string;
  onUnauthorized: () => void;
}

export function ReviewScreen({ token, onUnauthorized }: Props) {
  const at = useAt();
  const [kind, setKind] = useState<ItemKind>('draft');
  const [items, setItems] = useState<ItemSummary[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [version, setVersion] = useState(0); // bumped after an action, to reload the list
  const buttons = useRef(new Map<string, HTMLButtonElement>());
  const pressedKind = useRef<HTMLButtonElement | null>(null);
  const focusId = useRef<string | null>(null); // the item to focus once the list is drawn again
  const focusIndex = useRef<number | null>(null); // the first item of a page just loaded

  const failed = (key: string) => (key === 'admin.unauthorized' ? onUnauthorized() : setProblem(key));

  useEffect(() => {
    let live = true;
    setLoading(true);
    setProblem(null);
    void listItems(token, kind, null).then((result) => {
      if (!live) return;
      setLoading(false);
      if (result.ok) {
        setItems(result.data.items);
        setCursor(result.data.next_cursor);
      } else {
        setItems([]);
        setCursor(null);
        failed(result.key);
      }
    });
    return () => {
      live = false;
    };
  }, [token, kind, version]); // reload on another kind, and after an action

  useEffect(() => {
    if (selected !== null) return;
    if (focusId.current !== null) {
      const button = buttons.current.get(focusId.current) ?? pressedKind.current;
      focusId.current = null;
      button?.focus();
    } else if (focusIndex.current !== null) {
      const first = items[focusIndex.current];
      focusIndex.current = null;
      if (first !== undefined) buttons.current.get(first.id)?.focus();
    }
  });

  const more = async () => {
    if (cursor === null || loading) return;
    const start = items.length;
    setLoading(true);
    const result = await listItems(token, kind, cursor);
    setLoading(false);
    if (result.ok) {
      focusIndex.current = start;
      setItems((now) => [...now, ...result.data.items]);
      setCursor(result.data.next_cursor);
    } else {
      failed(result.key);
    }
  };

  if (selected !== null) {
    return (
      <ItemPanel
        token={token}
        id={selected}
        onBack={() => {
          focusId.current = selected;
          setSelected(null);
        }}
        onChanged={() => setVersion((v) => v + 1)}
        onUnauthorized={onUnauthorized}
      />
    );
  }
  return (
    <section className="review">
      <div className="kinds" role="group" aria-label={at('admin.lists')}>
        {ITEM_KINDS.map((name) => (
          <button
            type="button"
            key={name}
            aria-pressed={kind === name}
            ref={kind === name ? pressedKind : undefined}
            onClick={() => setKind(name)}
          >
            {at(`admin.kind.${name}`)}
          </button>
        ))}
      </div>
      {problem !== null && (
        <p className="problem" role="alert">
          {at(problem)}
        </p>
      )}
      {!loading && items.length === 0 && problem === null && <p className="hint">{at('admin.empty')}</p>}
      <ul className="items">
        {items.map((item) => (
          <li key={item.id}>
            <button
              type="button"
              className="item"
              ref={(element) => {
                if (element === null) buttons.current.delete(item.id);
                else buttons.current.set(item.id, element);
              }}
              onClick={() => setSelected(item.id)}
            >
              <span className="item-question" lang={langTag(item.language)}>
                {item.question}
              </span>
              <ItemMeta item={item} />
            </button>
          </li>
        ))}
      </ul>
      {loading && <p className="hint">{at('admin.loading')}</p>}
      {cursor !== null && (
        // Stays in place while a page loads, so the keyboard focus is not lost.
        <button type="button" className="link" aria-disabled={loading} onClick={() => void more()}>
          {at('admin.more')}
        </button>
      )}
    </section>
  );
}

/** A list row's line under its question. An approved answer that is not served carries a mark,
 *  so the committee finds it without opening each one (audit 2.1). Exported for the view tests. */
export function ItemMeta({ item }: { item: ItemSummary }) {
  const at = useAt();
  return (
    <span className="item-meta">
      {moment(item.created_at)}
      {item.language !== null && ` · ${item.language}`}
      {item.reports > 0 && ` · ${at('admin.reports_count', { count: item.reports })}`}
      {item.has_answer === false && ` · ${at('admin.no_answer')}`}
      {notServed(item) !== null && (
        <>
          {' · '}
          <span className="unservable-mark">{at('admin.unservable_mark')}</span>
        </>
      )}
    </span>
  );
}

interface PanelProps {
  token: string;
  id: string;
  onBack: () => void;
  onChanged: () => void;
  onUnauthorized: () => void;
}

// A refusal's message key, and the reason code it names, if any (admin.unservable, audit 2.1).
interface Problem {
  key: string;
  reason?: string;
}

function ItemPanel({ token, id, onBack, onChanged, onUnauthorized }: PanelProps) {
  const at = useAt();
  const refusal = useRefusal();
  const [item, setItem] = useState<ItemDetail | null>(null);
  const [problem, setProblem] = useState<Problem | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const problemLine = useRef<HTMLParagraphElement | null>(null);
  const focusProblem = useRef(false);

  useEffect(() => {
    let live = true;
    void getItem(token, id).then((result) => {
      if (!live) return;
      if (result.ok) setItem(result.data);
      else if (result.key === 'admin.unauthorized') onUnauthorized();
      else setProblem({ key: result.key });
    });
    return () => {
      live = false;
    };
  }, [token, id, onUnauthorized]);

  useEffect(() => {
    if (focusProblem.current) {
      focusProblem.current = false;
      problemLine.current?.focus();
    }
  });

  const acted = (result: Result<ItemDetail>, action: 'approved' | 'retired') => {
    if (result.ok) {
      setItem(result.data);
      setProblem(null);
      setSaved(`admin.saved.${action}`);
      onChanged();
    } else if (result.key === 'admin.unauthorized') {
      onUnauthorized();
    } else {
      focusProblem.current = true;
      setProblem(result.reason === undefined ? { key: result.key } : { key: result.key, reason: result.reason });
    }
  };

  return (
    <section className="review-item">
      <button type="button" className="link" onClick={onBack}>
        {at('admin.back')}
      </button>
      {problem !== null && (
        <p className="problem" role="alert" tabIndex={-1} ref={problemLine}>
          {refusal(problem.key, problem.reason)}
        </p>
      )}
      {item === null ? (
        problem === null && <p className="hint">{at('admin.loading')}</p>
      ) : (
        <ItemBody
          item={item}
          saved={saved}
          onApprove={async (note) => acted(await approveItem(token, item.id, note), 'approved')}
          onRetire={async (reason) => acted(await retireItem(token, item.id, reason), 'retired')}
        />
      )}
    </section>
  );
}

interface BodyProps {
  item: ItemDetail;
  saved: string | null;
  onApprove: (note: string) => Promise<void>;
  onRetire: (reason: string) => Promise<void>;
}

/** One item, read only apart from its actions. Exported for the view tests. */
export function ItemBody({ item, saved, onApprove, onRetire }: BodyProps) {
  const at = useAt();
  const code = useCode();
  const unservable = useUnservableName();
  const why = notServed(item);
  const heading = useRef<HTMLHeadingElement | null>(null);
  const savedLine = useRef<HTMLParagraphElement | null>(null);
  const allowed = actionsFor(item.status);
  const hasAnswer = item.sentences.length > 0;

  useEffect(() => {
    heading.current?.focus(); // the item was just opened from the list
  }, []);
  useEffect(() => {
    if (saved !== null) savedLine.current?.focus(); // the action's form may be gone now
  }, [saved]);

  return (
    <article>
      <h2 className="item-title" tabIndex={-1} ref={heading} lang={langTag(item.language)}>
        {item.question}
      </h2>
      <p className="item-meta">
        <span className={`status status-${item.status}`}>{at(`admin.status.${item.status}`)}</span>{' '}
        {at('admin.asked', { at: moment(item.created_at) })}
        {item.language !== null && ` · ${item.language}`}
        {item.decision !== null && ` · ${code(item.decision)}`}
      </p>
      {why !== null && <p className="unservable">{at('admin.unservable_line', { why: unservable(why) })}</p>}
      {saved !== null && (
        <p className="saved" role="status" tabIndex={-1} ref={savedLine}>
          {at(saved)}
        </p>
      )}
      <h3>{at('admin.answer')}</h3>
      {hasAnswer ? (
        <AnswerCard view={itemToView(item)} onAsk={() => {}} onRetry={() => {}} />
      ) : (
        <>
          {typeof item.fixed_text === 'string' && item.fixed_text !== '' && (
            <figure className="fixed-reply">
              <figcaption>{at('admin.fixed_reply')}</figcaption>
              <blockquote className="fixed" lang={langTag(item.language)}>
                {item.fixed_text}
              </blockquote>
            </figure>
          )}
          <p className="hint">{at('admin.no_shown_answer')}</p>
        </>
      )}
      {item.passages.length > 0 && (
        <section className="sources">
          <h3>{at('admin.sources')}</h3>
          <p className="hint">{at('admin.sources_hint')}</p>
          {numberedPassages(item).map(({ number, passage }) => (
            <figure key={passage.passage_id}>
              <figcaption>
                {number !== null && `[${number}] `}
                {passage.reference.display}
              </figcaption>
              <blockquote>{passage.text}</blockquote>
            </figure>
          ))}
        </section>
      )}
      {item.reports.length > 0 && (
        <section className="reports">
          <h3>{at('admin.reports')}</h3>
          <ul>
            {item.reports.map((row, i) => (
              <li key={i}>
                <strong>{code(row.kind)}</strong> · {moment(row.created_at)} · {row.note ?? at('admin.report_note_none')}
              </li>
            ))}
          </ul>
        </section>
      )}
      {item.history.length > 0 && (
        <section className="history">
          <h3>{at('admin.history')}</h3>
          <ul>
            {item.history.map((row, i) => (
              <li key={i}>
                {moment(row.at)} · {code(row.action)} · {row.by}
                {row.note !== null && ` · ${row.note}`}
              </li>
            ))}
          </ul>
        </section>
      )}
      <div className="review-actions">
        {allowed.approve && hasAnswer && <ActionForm action="approve" onSubmit={onApprove} />}
        {allowed.retire && <ActionForm action="retire" onSubmit={onRetire} />}
      </div>
    </article>
  );
}

function ActionForm({ action, onSubmit }: { action: 'approve' | 'retire'; onSubmit: (text: string) => Promise<void> }) {
  const at = useAt();
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const label = action === 'approve' ? at('admin.note') : at('admin.reason');
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!canSubmit(action, text)) return;
    setBusy(true);
    await onSubmit(text);
    setBusy(false);
    setText('');
  };
  return (
    <form className={`action action-${action}`} onSubmit={submit}>
      <label>
        {label}
        <textarea rows={2} maxLength={MAX_NOTE_CHARS} value={text} onChange={(event) => setText(event.target.value)} />
      </label>
      <button type="submit" disabled={busy || !canSubmit(action, text)}>
        {busy ? at('admin.saving') : at(`admin.${action}`)}
      </button>
    </form>
  );
}
