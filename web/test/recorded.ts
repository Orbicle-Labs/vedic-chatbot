// The recorded streams of tests/fixtures, as the page's events, for the tests.

import { loadStreams } from '../fake/replay.ts';
import type { StreamEvent } from '../src/stream/events.ts';
import { toStreamEvent } from '../src/stream/events.ts';

export const STREAMS = loadStreams();

export function recordedStream(name: string): StreamEvent[] {
  const events = STREAMS.get(name);
  if (events === undefined) {
    throw new Error(`no recorded stream named ${name}`);
  }
  return events.map((recorded) => {
    const event = toStreamEvent(recorded.event, JSON.stringify(recorded.data));
    if (event === null) {
      throw new Error(`the page does not know the recorded event ${recorded.event}`);
    }
    return event;
  });
}
