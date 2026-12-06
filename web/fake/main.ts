// npm run fake: the fake API on http://127.0.0.1:5180 (VEDIC_FAKE_PORT to change it).
// Port 5173 is the page, and 8010 is session D's real API.

import { createFakeServer, loadStreams } from './replay.ts';
import { summaryStreams } from './summary.ts';

const port = Number(process.env.VEDIC_FAKE_PORT ?? '5180');
const streams = loadStreams();
for (const [name, events] of summaryStreams(streams)) {
  streams.set(name, events); // hand-made: the server's summary (X8.2) is not recorded yet
}
const server = createFakeServer({ streams });

server.listen(port, '127.0.0.1', () => {
  const names = [...streams.keys()].join(', ');
  console.log(`Fake API on http://127.0.0.1:${port}`);
  console.log(`Name a stream in the question to replay it: ${names}. Or "busy" (429), "paused" (503).`);
});
