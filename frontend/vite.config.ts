import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';
// Build identity shown in the footer (UX-19): deploy passes
// BUILD_HASH=<git short HEAD> (Docker build arg); 'dev' when unset.
const buildHash = (globalThis as { process?: { env?: Record<string, string> } })
  .process?.env?.BUILD_HASH || 'dev';

// Served under /workspace/ (first vertical slice route). Dev proxy to the
// existing FastAPI backend (unchanged); in production the built bundle is
// same-origin, so /api stays absolute-relative.
export default defineConfig({
  base: '/workspace/',
  plugins: [react()],
  define: {
    __BUILD_HASH__: JSON.stringify(buildHash),
    __BUILD_DATE__: JSON.stringify(new Date().toISOString().slice(0, 10)),
  },
  build: {
    // Vendor chunks stay cache-stable across app changes; heavy lazy
    // surfaces (labs, setup/cost panel, exports) split via dynamic
    // import in App.tsx. React Flow is canvas-core, so its chunk is
    // eager (modulepreloaded) — split for caching, not deferral.
    rollupOptions: {
      output: {
        manualChunks(id: string) {
          if (id.includes('node_modules/@xyflow/')) return 'vendor-flow';
          if (/node_modules\/(react|react-dom|scheduler)\//.test(id)) return 'vendor-react';
          return undefined;
        },
      },
    },
  },
  server: {
    port: 5173,
    proxy: { '/api': 'http://127.0.0.1:8000', '/health': 'http://127.0.0.1:8000', '/static': 'http://127.0.0.1:8000' },
  },
  test: { environment: 'node', include: ['src/**/*.test.ts'] },
});
