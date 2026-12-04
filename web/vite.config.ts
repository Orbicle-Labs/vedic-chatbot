import { fileURLToPath } from 'node:url';

import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// The page runs on port 5173, session X's port. The page calls /v1 and /healthz on its own
// address, and Vite passes them on to the API: the fake one by default (npm run fake, port 5180),
// or session D's API with VEDIC_WEB_API=http://127.0.0.1:8010. On the server, Caddy does the same.
const api = process.env.VEDIC_WEB_API ?? 'http://127.0.0.1:5180';
const proxy = { '/v1': api, '/healthz': api };

// Two pages: the public chat page, and the admin page (review screen and numbers), built apart so
// that no admin code ships with the chat page.
const pages = {
  main: fileURLToPath(new URL('index.html', import.meta.url)),
  admin: fileURLToPath(new URL('admin.html', import.meta.url)),
};

export default defineConfig({
  plugins: [react()],
  server: { host: '127.0.0.1', port: 5173, strictPort: true, proxy },
  preview: { host: '127.0.0.1', port: 4173, strictPort: true, proxy },
  build: { rolldownOptions: { input: pages } },
});
