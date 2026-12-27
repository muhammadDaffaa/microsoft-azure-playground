import { defineConfig } from '@playwright/test';

// E2E runs the Vite dev server (base /workspace/) against a local FastAPI
// backend on :8000 (start: PUBLIC_SESSIONS=1 DATA_DIR=/tmp/pg uvicorn app.main:app --port 8000
// from repo root).
export default defineConfig({
  testDir: './e2e',
  // Serial: parallel workers on the small dev VM starve the long basic-vnet
  // journey past its 30s test timeout (rerun 27 Dec 2026: parallel 11/12,
  // serial 12/12 in 1.1m).
  workers: 1,
  use: { baseURL: 'http://127.0.0.1:5173' },
  webServer: {
    command: 'npm run dev -- --host 127.0.0.1',
    url: 'http://127.0.0.1:5173/workspace/',
    reuseExistingServer: true,
    timeout: 60_000,
  },
});
