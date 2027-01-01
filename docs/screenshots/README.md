# Azure Playground — UI/UX screenshot evidence

Visual evidence of the Azure Playground interface evolution. All captures use
built-in example/demo content only — no customer data, no Azure subscription,
no credentials, no secrets.

## Current UI — 01 Jan 2027 (`current-2027-01-01/`)

Captured locally (Playwright/Chromium, fresh anonymous session, example
network) from the deployed build line `e6b6588` (dark NetLab-style shell,
Packet Flow v2, landing-zone scope, governance schema v4; deployed live
30 Dec 2026 at https://azureplayground.eastasia.cloudapp.azure.com/).

| File | Surface |
|---|---|
| `01-welcome-{desktop,phone}.png` | Welcome dialog (guided lab / example / blank) |
| `02-build-example-{desktop,phone}.png` | Build mode, example VNet, catalog + Properties |
| `03-test-{desktop,phone}.png` | Test mode, ping test bar |
| `04-learn-{desktop,phone}.png` | Learn mode, guided labs |
| `05-build-{desktop,phone}.png` | Build mode after mode round-trip |

Desktop 1440×900, phone 390×844. Footer: "build dev" because the capture ran
against the local dev server, not the production bundle.

## Archive

- `archive/2026-12-30-netlab-darkshell/` — 19 captures from the 30 Dec 2026
  relayout iterations: ComfyUI → DarkShell → Deslop, Packet Flow v2,
  Landing Zone scope/properties (desktop + phone).
- `archive/2026-12-22-early-lab/` — 33 captures from the 22 Dec 2026 early
  lab UI (v2 → v4 polish, hierarchy, landing zone, WAF pillars, setup flow).

Earlier audit evidence also lives in `docs/audit/r1/` (EV-03/EV-06).

## Notes

- Azure icons © Microsoft; independent lab, not endorsed.
- Example resource names/IPs (vm-web, 10.0.1.4, rg-app-prod) are the app's
  built-in demo topology, not a real environment.
- Regenerate current set: start backend
  (`PUBLIC_SESSIONS=1 DATA_DIR=/tmp/pg uvicorn app.main:app --port 8000`) and
  frontend dev server, then drive Welcome → Open example network → Test →
  Learn → Build at desktop and phone viewports.
