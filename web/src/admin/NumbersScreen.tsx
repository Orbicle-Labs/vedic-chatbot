// X4.1: the page of numbers, from GET /v1/ops/numbers (#101): cost per day, time per stage, the
// share of declines, the most asked questions. Numbers only, except questions asked 3+ times.

import { useEffect, useRef, useState } from 'react';
import type { KeyboardEvent, ReactNode } from 'react';

import { getNumbers } from './api.ts';
import { stepDay, summarise } from './review.ts';
import type { DaySummary } from './review.ts';
import { useAt, useCode, useStageName } from './lang.tsx';
import { moment, percent, usd } from './texts.ts';
import type { Numbers } from './types.ts';

const WINDOWS = [7, 14, 30, 90];

interface Props {
  token: string;
  onUnauthorized: () => void;
}

export function NumbersScreen({ token, onUnauthorized }: Props) {
  const at = useAt();
  const [days, setDays] = useState(14);
  const [numbers, setNumbers] = useState<Numbers | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    void getNumbers(token, days).then((result) => {
      if (!live) return;
      if (result.ok) {
        setNumbers(result.data);
        setProblem(null);
      } else if (result.key === 'admin.unauthorized') {
        onUnauthorized();
      } else {
        setProblem(result.key);
      }
    });
    return () => {
      live = false;
    };
  }, [token, days, onUnauthorized]);

  return (
    <section className="numbers">
      <div className="kinds" role="group" aria-label={at('numbers.window')}>
        {WINDOWS.map((n) => (
          <button type="button" key={n} aria-pressed={days === n} onClick={() => setDays(n)}>
            {at('numbers.days', { days: n })}
          </button>
        ))}
      </div>
      {problem !== null && (
        <p className="problem" role="alert">
          {at(problem)}
        </p>
      )}
      {numbers !== null && <NumbersBody numbers={numbers} />}
    </section>
  );
}

/** The page for one set of numbers. Exported for the view tests. */
export function NumbersBody({ numbers }: { numbers: Numbers }) {
  const at = useAt();
  const code = useCode();
  const stageName = useStageName();
  const sums = summarise(numbers);
  return (
    <div className="numbers-body">
      <p className="hint">{at('numbers.generated', { at: moment(numbers.generated_at) })}</p>
      <div className="tiles">
        <Tile label={at('numbers.questions')} value={sums.totalQuestions.toLocaleString('en-IN')} />
        <Tile label={at('numbers.cost')} value={usd(sums.totalUsd)} />
        <Tile label={at('numbers.declined')} value={percent(sums.declineShare)} />
      </div>

      <h3>{at('numbers.cost_chart')}</h3>
      {sums.days.length > 0 && sums.maxUsd === 0 && <p className="hint">{at('numbers.no_cost')}</p>}
      <CostChart days={sums.days} maxUsd={sums.maxUsd} />

      <h3>{at('numbers.per_day')}</h3>
      <TableWrap label={at('numbers.per_day')}>
        <table>
          <thead>
            <tr>
              <th scope="col">{at('numbers.date')}</th>
              <th scope="col">{at('numbers.questions')}</th>
              <th scope="col">{at('numbers.cost')}</th>
              <th scope="col">{at('numbers.declined')}</th>
            </tr>
          </thead>
          <tbody>
            {sums.days.map((d) => (
              <tr key={d.date}>
                <td>{d.date}</td>
                <td>{d.questions}</td>
                <td>{usd(d.usd)}</td>
                <td>{percent(d.declineShare)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableWrap>

      <h3>{at('numbers.stages')}</h3>
      <TableWrap label={at('numbers.stages')}>
        <table>
          <thead>
            <tr>
              <th scope="col">{at('numbers.stage')}</th>
              <th scope="col">{at('numbers.p50')}</th>
              <th scope="col">{at('numbers.p90')}</th>
              <th scope="col">{at('numbers.count')}</th>
            </tr>
          </thead>
          <tbody>
            {numbers.stage_ms.map((row) => (
              <tr key={row.stage}>
                <td>{stageName(row.stage)}</td>
                <td>{row.p50.toLocaleString('en-IN')}</td>
                <td>{row.p90.toLocaleString('en-IN')}</td>
                <td>{row.count.toLocaleString('en-IN')}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableWrap>

      <h3>{at('numbers.decisions')}</h3>
      <TableWrap label={at('numbers.decisions')}>
        <table>
          <thead>
            <tr>
              <th scope="col">{at('numbers.decision')}</th>
              <th scope="col">{at('numbers.count')}</th>
              <th scope="col">{at('numbers.share')}</th>
            </tr>
          </thead>
          <tbody>
            {numbers.decisions.map((row) => (
              <tr key={row.decision}>
                <td>{code(row.decision)}</td>
                <td>{row.count.toLocaleString('en-IN')}</td>
                <td>{percent(row.share)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableWrap>

      {numbers.top_questions !== undefined && (
        <section className="top-questions">
          <h3>{at('numbers.top')}</h3>
          <p className="hint">{at('numbers.top_note', { count: numbers.top_questions.min_count })}</p>
          {numbers.top_questions.items.length === 0 ? (
            <p className="hint">{at('numbers.none')}</p>
          ) : (
            <ol>
              {numbers.top_questions.items.map((row) => (
                <li key={row.question}>
                  {row.question} <span className="count">· {row.count}</span>
                </li>
              ))}
            </ol>
          )}
        </section>
      )}
    </div>
  );
}

/** A table that may scroll sideways on a phone: the keyboard can reach it and scroll it, and
 *  a screen reader hears its name. */
function TableWrap({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="table-wrap" role="region" aria-label={label} tabIndex={0}>
      {children}
    </div>
  );
}

function Tile({ label, value }: { label: string; value: string }) {
  return (
    <div className="tile">
      <span className="tile-label">{label}</span>
      <span className="tile-value">{value}</span>
    </div>
  );
}

// One series, one hue: no legend (the heading names it). Columns at most 24px wide with a 4px
// rounded top, square at the baseline. A hairline grid. The highest day is labelled; every
// column shows its date and value on hover, and the keyboard reads the days with the arrow keys
// from one tab stop (not 90). The per-day table is the table view.
const CHART_H = 180;
const PAD = { top: 22, right: 8, bottom: 24, left: 44 };

function niceMax(value: number): number {
  if (value <= 0) return 1;
  const step = 10 ** Math.floor(Math.log10(value));
  for (const m of [1, 2, 2.5, 5, 10]) {
    if (m * step >= value) return m * step;
  }
  return 10 * step;
}

function columnPath(x: number, y: number, width: number, height: number): string {
  const r = Math.min(4, width / 2, height);
  const bottom = y + height;
  return `M${x},${bottom}V${y + r}Q${x},${y} ${x + r},${y}H${x + width - r}Q${x + width},${y} ${x + width},${y + r}V${bottom}Z`;
}

export function CostChart({ days, maxUsd }: { days: DaySummary[]; maxUsd: number }) {
  const at = useAt();
  const [active, setActive] = useState<number | null>(null);
  // Drawn one unit to one pixel across the box once its width is known, so the 11px labels stay
  // 11px at any width (X8.1). Never under 320 units or 6 a day: a long window then scrolls.
  const box = useRef<HTMLDivElement | null>(null);
  const [boxWidth, setBoxWidth] = useState<number | null>(null);
  useEffect(() => {
    const element = box.current;
    if (element === null || typeof ResizeObserver === 'undefined') return undefined;
    const observer = new ResizeObserver((entries) => {
      const seen = entries[0]?.contentRect.width;
      if (seen !== undefined && seen > 0) setBoxWidth(Math.floor(seen));
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  const natural = days.length * 26 + PAD.left + PAD.right;
  const width = Math.max(320, days.length * 6 + PAD.left + PAD.right, boxWidth ?? natural);
  const plotW = width - PAD.left - PAD.right;
  const plotH = CHART_H - PAD.top - PAD.bottom;
  const top = niceMax(maxUsd);
  const band = days.length > 0 ? plotW / days.length : plotW;
  const barW = Math.max(2, Math.min(24, band - 2));
  const y = (value: number) => PAD.top + plotH - (value / top) * plotH;
  const highest = days.reduce((best, d, i) => (best === -1 || d.usd > (days[best]?.usd ?? 0) ? i : best), -1);
  const ticks = [0, top / 2, top];
  const labelEvery = Math.ceil(days.length / 6);
  const shown = active === null ? null : days[active];

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const next = stepDay(active, event.key, days.length);
    if (next !== null) {
      event.preventDefault();
      setActive(next);
    }
  };

  return (
    <div
      ref={box}
      className="chart"
      tabIndex={days.length > 0 ? 0 : undefined}
      role="group"
      aria-label={`${at('numbers.cost_chart')}. ${at('numbers.chart_keys')}`}
      onKeyDown={onKeyDown}
      onFocus={() => setActive((now) => now ?? (days.length > 0 ? days.length - 1 : null))}
      onBlur={() => setActive(null)}
    >
      <svg width={width} height={CHART_H} viewBox={`0 0 ${width} ${CHART_H}`} role="img" aria-label={at('numbers.cost_chart')} onPointerLeave={() => setActive(null)}>
        {shown !== null && shown !== undefined && active !== null && (
          // The active day, visible even when it cost nothing and has no column.
          <rect className="band" x={PAD.left + active * band} y={PAD.top} width={band} height={plotH} />
        )}
        {ticks.map((tick) => (
          <g key={tick}>
            <line className="grid" x1={PAD.left} x2={width - PAD.right} y1={y(tick)} y2={y(tick)} />
            <text className="axis" x={PAD.left - 6} y={y(tick) + 4} textAnchor="end">
              {usd(tick)}
            </text>
          </g>
        ))}
        {days.map((d, i) => {
          const x = PAD.left + i * band + (band - barW) / 2;
          const h = Math.max(0, PAD.top + plotH - y(d.usd));
          return (
            <g key={d.date}>
              {h > 0 && <path className={i === active ? 'bar active' : 'bar'} d={columnPath(x, y(d.usd), barW, h)} />}
              {i === highest && h > 0 && (
                <text className="value" x={x + barW / 2} y={y(d.usd) - 6} textAnchor="middle">
                  {usd(d.usd)}
                </text>
              )}
              {i % labelEvery === 0 && (
                <text className="axis" x={x + barW / 2} y={CHART_H - 6} textAnchor="middle">
                  {d.date.slice(5)}
                </text>
              )}
              <rect
                className="hit"
                x={PAD.left + i * band}
                y={PAD.top}
                width={band}
                height={plotH}
                aria-label={`${d.date}: ${usd(d.usd)}`}
                onPointerEnter={() => setActive(i)}
              />
            </g>
          );
        })}
      </svg>
      {shown !== null && shown !== undefined && (
        <div className="tooltip" role="status">
          <strong>{usd(shown.usd)}</strong> <span>{shown.date}</span>
        </div>
      )}
    </div>
  );
}
