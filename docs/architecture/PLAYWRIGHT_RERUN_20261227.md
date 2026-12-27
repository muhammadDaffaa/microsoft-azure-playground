# Playwright rerun — 27 Dec 2026

Closes the UNVERIFIED "Playwright 12/12" claim from the 25 Dec 2026
post-implementation audit (suite not rerun then).

## Result

- Suite: 7 spec files, 12 tests (`frontend/e2e/`), @playwright/test 1.66.1,
  Chromium headless shell, Vite dev server + local FastAPI (`PUBLIC_SESSIONS=1`,
  throwaway `DATA_DIR`).
- **12 passed, 0 failed** (serial, 1.1m): basic-vnet ×2, icons-exports,
  labs ×3, m1-trust ×2, markdown-export, phase3-designer, r1-journey ×2.
- Axe (r1-journey a11y): zero critical/serious violations — PASS.

## Defects found and fixed

1. **Pricing cold-cache fetch 429 (product bug).** `app/pricing.py` fetched
   every meter of a service in a region (paginated, tens of seconds) and hit
   Retail Prices HTTP 429, so cost estimate never rendered on cold cache.
   Fix: narrow the OData filter by baseline `skuName`; cache key includes SKU.
   Cold-cache `/api/cost` southeastasia 2×VM: ESTIMATE $175.20/month in 4.2s.
   Regression assert in `tests/test_pricing.py` (fetcher must receive SKU).
2. **Parallel workers starve the long journey (test infra).** Default
   parallel run: 11/12, basic-vnet journey exceeded its 30s timeout on the
   small dev VM. `playwright.config.ts` now sets `workers: 1`.

## Still unverified

- Live-URL UI click-through: local Chromium cannot tunnel through the dev
  VM egress proxy to the production hostname; Pi Chromium lacks libatk.
  Live `/health` (200, simcore-0.6.0, catalog 93/playable 47) verified by
  curl; the same welcome → guided lab → Passed 100/100 journey passes
  against the local stack.
