// X2.1: list draft and reported answers (and the approved and retired ones), read one with its
// sources, approve it, retire it. The answer is drawn with the chat page's own answer card.

import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';

import { AnswerCard } from '../components/AnswerCard.tsx';
import { approveItem, getItem, listItems, retireItem } from './api.ts';
import type { Result } from './api.ts';
import { MAX_NOTE_CHARS, actionsFor, canSubmit, itemToView, numberedPassages } from './review.ts';
import { useAt, useCode } from './lang.tsx';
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

  const more = async () => {
    if (cursor === null) return;
    setLoading(true);
    const result = await listItems(token, kind, cursor);
    setLoading(false);
    if (result.ok) {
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
        onBack={() => setSelected(null)}
        onChanged={() => setVersion((v) => v + 1)}
        onUnauthorized={onUnauthorized}
      />
    );
  }
  return (
    <section className="review">
      <div className="kinds" role="tablist">
        {ITEM_KINDS.map((name) => (
          <button type="button" role="tab" key={name} aria-selected={kind === name} onClick={() => setKind(name)}>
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
            <button type="button" className="item" onClick={() => setSelected(item.id)}>
              <span className="item-question">{item.question}</span>
              <span className="item-meta">
                {moment(item.created_at)}
                {item.language !== null && ` · ${item.language}`}
                {item.reports > 0 && ` · ${at('admin.reports_count', { count: item.reports })}`}
                {item.has_answer === false && ` · ${at('admin.no_answer')}`}
              </span>
            </button>
          </li>
        ))}
      </ul>
      {loading && <p className="hint">{at('admin.loading')}</p>}
      {cursor !== null && !loading && (
        <button type="button" className="link" onClick={() => void more()}>
          {at('admin.more')}
        </button>
      )}
    </section>
  );
}

interface PanelProps {
  token: string;
  id: string;
  onBack: () => void;
  onChanged: () => void;
  onUnauthorized: () => void;
}

function ItemPanel({ token, id, onBack, onChanged, onUnauthorized }: PanelProps) {
  const at = useAt();
  const [item, setItem] = useState<ItemDetail | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    void getItem(token, id).then((result) => {
      if (!live) return;
      if (result.ok) setItem(result.data);
      else if (result.key === 'admin.unauthorized') onUnauthorized();
      else setProblem(result.key);
    });
    return () => {
      live = false;
    };
  }, [token, id, onUnauthorized]);

  const acted = (result: Result<ItemDetail>, action: 'approved' | 'retired') => {
    if (result.ok) {
      setItem(result.data);
      setProblem(null);
      setSaved(`admin.saved.${action}`);
      onChanged();
    } else if (result.key === 'admin.unauthorized') {
      onUnauthorized();
    } else {
      setProblem(result.key);
    }
  };

  return (
    <section className="review-item">
      <button type="button" className="link" onClick={onBack}>
        {at('admin.back')}
      </button>
      {problem !== null && (
        <p className="problem" role="alert">
          {at(problem)}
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
  const allowed = actionsFor(item.status);
  const hasAnswer = item.sentences.length > 0;
  return (
    <article>
      <h2 className="item-title">{item.question}</h2>
      <p className="item-meta">
        <span className={`status status-${item.status}`}>{at(`admin.status.${item.status}`)}</span>{' '}
        {at('admin.asked', { at: moment(item.created_at) })}
        {item.language !== null && ` · ${item.language}`}
        {item.decision !== null && ` · ${code(item.decision)}`}
      </p>
      {saved !== null && (
        <p className="saved" role="status">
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
              <blockquote className="fixed">{item.fixed_text}</blockquote>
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
