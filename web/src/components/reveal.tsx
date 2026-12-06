// The reveal in the page (X8.3): one cursor per answer that walks the words of its checked text.
// Off unless the page turns it on, so the rendered tests and a visitor who asks for reduced
// motion see each text whole as soon as it arrives.

import { createContext, useContext, useEffect, useState } from 'react';

import { REVEAL_TICK_MS, revealStep } from '../stream/reveal.ts';

/** True where words should appear one after another. App sets it; the default shows text whole. */
export const RevealContext = createContext(false);

/** The visitor's wish for less motion, followed while the page is open. */
export function useReducedMotion(): boolean {
  const query = '(prefers-reduced-motion: reduce)';
  const [reduced, setReduced] = useState(() => globalThis.matchMedia?.(query).matches ?? false);
  useEffect(() => {
    const list = globalThis.matchMedia?.(query);
    if (list === undefined) return undefined;
    const follow = () => setReduced(list.matches);
    list.addEventListener('change', follow);
    return () => list.removeEventListener('change', follow);
  }, []);
  return reduced;
}

/**
 * How many words of a run of text show now. `run` names the run: when it changes (the summary
 * came, so the cursor walks the summary now), the count starts again from 0. `total` may grow
 * while the stream brings more text; the cursor then goes on from where it is. `whole` shows the
 * run whole at once: text the visitor has already read is never typed out again.
 */
export function useReveal(run: string, total: number, whole = false): number {
  const animate = useContext(RevealContext) && !whole;
  const [state, setState] = useState(() => ({ run, words: animate ? 0 : Number.POSITIVE_INFINITY }));
  const words = state.run === run ? state.words : 0;
  useEffect(() => {
    if (!animate || words >= total) return undefined;
    const timer = setTimeout(() => {
      setState({ run, words: Math.min(total, words + revealStep(total - words)) });
    }, REVEAL_TICK_MS);
    return () => clearTimeout(timer);
  }, [animate, run, words, total]);
  return animate ? Math.min(words, total) : total;
}

/** Seconds since the component first drew, counted while `running`. */
export function useSeconds(running: boolean): number {
  const [start] = useState(() => Date.now());
  const [now, setNow] = useState(start);
  useEffect(() => {
    if (!running) return undefined;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [running]);
  return Math.floor((now - start) / 1000);
}
