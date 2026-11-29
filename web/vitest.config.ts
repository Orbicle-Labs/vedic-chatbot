import { defineConfig } from 'vitest/config';

// Vitest runs only the tests of the React view (*.test.tsx), which need the JSX transform.
// The stream, the fold and the fake server are tested by `npm test` with Node alone.
export default defineConfig({
  test: {
    include: ['test/**/*.test.tsx'],
    environment: 'node',
  },
});
