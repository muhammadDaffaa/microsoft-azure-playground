import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';

// Served under /workspace/ (first vertical slice route). Dev proxy to the
// existing FastAPI backend (unchanged); in production the built bundle is
// same-origin, so /api stays absolute-relative.
export default defineConfig({
  base: '/workspace/',
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { '/api': 'http://127.0.0.1:8000', '/health': 'http://127.0.0.1:8000', '/static': 'http://127.0.0.1:8000' },
  },
  test: { environment: 'node', include: ['src/**/*.test.ts'] },
});
