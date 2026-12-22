# Azure Architecture Playground — dynamic prototype (Pi)
FastAPI + SQLite + static canvas. LAN/Tailscale only (192.168.1.6:8030, 100.72.191.116:8030), no public/Funnel, no Azure credentials.
Playable = AZ-700 scope first (47 of 93 catalog), catalog-only rows labelled, simulation behaviour MISSING not invented.
Catalog AZ models verified 22 Dec 2026 vs Microsoft Learn (see scripts/build_catalog.py).

## Icons (22 Dec 2026)
Official Microsoft Azure architecture icons V25, unmodified, product name beside icon
(draw.io style) in canvas/palette/inspector: `app/static/icons/` + `NOTICE.txt` +
`manifest.json`, regenerate via `scripts/fetch_icons.py`. 91/93 catalog services;
Microsoft Entra ID + Microsoft Fabric are in separate Microsoft packs -> generic
glyph fallback. Terms: diagrams/training/documentation only (Learn icons page).

## Hover scope cards (22 Dec 2026)
Hover/focus any icon (canvas or palette) -> quick card: one-line purpose +
🌐 Global / 📍 Regional pill + AZ model. Scope derives from validated az_model
only (nonregional -> global; playable else regional; catalog-only -> MISSING,
never guessed). Palette badge G/R/? for scanning; inspector shows scope tag.
Counts: 5 global, 42 regional, 46 scope-MISSING.

## UI v2 (22 Dec 2026) — English, icon-first
Packet Tracer style canvas (drag devices from bottom palette, link tool, packet animation, event table) + AWS Skill Builder style lab rail (3 labs, predict → reveal → check). Minimal text; detail in inspector / Why / Check.

## Prototype components (dynamic-v1, 22 Dec 2026)
1. **Docs-validated catalog** (`app/catalog.json`) — role + AZ model + source + checked date per service.
2. **Scenario-as-data** (`app/scenarios/*.json`) — what-if question, initial state, injects, predict A/B/C, facts+provenance, debrief. New scenario = new JSON, no engine change. Validate with expert-dynamic-web-programming `scenario_check.py`.
3. **Pure simulation engine** (`app/engine.py`) — deterministic state → flow/attack/failure event log; control toggles flip outcomes.
4. **Region/AZ canvas** (`app/static/index.html`) — AZ 1–3 + global lane, tap-to-move, animation is a view over the log, step scrubber, reduced-motion respected.
5. **Control toggles** — WAF, Private Endpoint, Private DNS link, Managed Identity, DDoS, Backup.
6. **Event log + text twin** — numbered steps from the same log (accessibility/shareable).
7. **Predict → reveal → debrief** — grading vs simulated outcome, quiz, teach-back, weak-area tag.
8. **SQLite persistence** — saved designs + scenario runs (`/api/runs`).

Scenarios: `az2-down-web`, `sqli-waf`, `private-endpoint-dns`.
API: `/health` `/api/catalog` `/api/presets` `/api/components` `/api/scenarios[/{id}[/run]]` `/api/simulate` `/api/designs` `/api/validate` `/api/runs`.
Run: docker compose up -d --build · Tests: pytest tests/ (8) · Refresh diff: scripts/catalog_refresh.py (report only)
Phase 2: Retail Prices estimate + cache, WAF rubric, PNG/Markdown export, catalog to 200+. Pricing currently MISSING by design.
GitHub: private repo `muhammadDaffaa/azure-playground`; CI (`.github/workflows/ci.yml`)
runs pytest + JSON validation + Docker build on push/PR. Deploy stays Pi-side
(LAN/Tailscale only) — CI does not deploy.
