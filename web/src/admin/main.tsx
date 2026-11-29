import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';

import '../app.css';
import './admin.css';
import { AdminApp } from './AdminApp.tsx';

const root = document.getElementById('root');
if (root === null) {
  throw new Error('admin.html has no #root');
}
createRoot(root).render(
  <StrictMode>
    <AdminApp />
  </StrictMode>,
);
