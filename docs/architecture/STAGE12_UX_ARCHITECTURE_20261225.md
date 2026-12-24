# Stage 12 — UX & Architecture Review (25 Dec 2026)

Read-only review. No code changed. Evidence: repo HEAD `119b2ec`,
Vitest 74 PASS rerun this stage, source inspection of
`frontend/src/App.tsx` (1,249 lines), `store.ts` (388), `ParityPanel.tsx`,
`styles.css` (201), `app/main.py` (1,423), `app/labs.py` (1,534).
Production UI not re-verified this stage (footer `b30ee69`, 24 Dec 2026).

## Per-area assessment

### 1. Hierarchy navigation — PARTIALLY VERIFIED
Setup chain MG → Subscription → RG → Region + hierarchy explorer tree
(rename, RG region) in `ParityPanel.tsx`. Gaps: explorer is a collapsed
`<details>` inside the left panel, not a persistent navigator; selecting a
hierarchy node does not filter/highlight canvas resources; no breadcrumb
jump from a canvas resource back to its RG/subscription. Improvement:
click-to-highlight + resource count per RG; keep explorer visible in
Build mode.

### 2. Canvas usability — VERIFIED core, gaps known
Drag-drop palette, nested VNet > Subnet, zoom/pan (`Controls`, minZoom
0.2), multi-select shift-click, general undo/redo, typed-edge legend.
Gaps: no box selection (removed Phase 3, React Flow controlled-node loop),
no group-move for multi-selection, no MiniMap, no snap-to-grid/alignment,
no keyboard delete (Delete/Backspace not bound — verified by grep; only
inspector buttons + confirm), palette drag has no touch alternative
beyond tap-to-add. Improvement order: keyboard delete + group-move first
(cheap, daily-use), MiniMap only if large topologies appear in G2 testing.

### 3. Resource configuration — PARTIALLY VERIFIED
Inspector edits VM/NIC/VNet/Subnet/NSG/route-table/peering with inline IP
validation and plain-language labels; id hidden under Advanced. Gaps:
inspector is one long scroll (no sections/tabs per resource), NSG rule
editor is table-like inputs without priority-order visual, config errors
surface as text under fields but there is no summary "N problems" list
linking to the offending resource. Improvement: validation summary panel
fed by existing backend findings, click → select resource.

### 4. Traffic flow visualization — VERIFIED scoped
Result card (Allowed/Blocked + why), hop-by-hop timeline, packet
inspector, playback pause/step/speed, overlay animated only when
delivered, STALE marker after topology edit. Gaps: overlay is a single
edge path, not per-hop node highlighting synced to playhead; timeline
and canvas are not linked (clicking a hop does not focus the node).
Improvement: playhead → node highlight sync; hop click → inspector.

### 5. Error handling — PARTIALLY VERIFIED
API errors surface via `role="alert"` banner with operation prefix
("Project list failed — …"); disabled buttons carry reasons; destructive
actions confirm. Gaps: no React error boundary (a render crash = blank
page — the Phase 3 box-selection loop proved this failure mode), catalog/
account fetch failures are silent (`catch(() => setCatalog([]))` — empty
palette with no explanation), errors are single-slot (new error replaces
old, no history). Improvement: error boundary with reload + draft-export
escape hatch; visible "catalog failed to load, retry" state.

### 6. State synchronization — VERIFIED scoped
Single Zustand store; saved/unsaved derived from topology fingerprint +
name + meta; STALE flags for simulation and cost after edits; undo
history coalesces typing. Gaps: no optimistic-lock/version check on save
(two tabs editing one project = last write wins silently; revisions API
exists but no conflict warning), share read-only view still allows local
edits that look saved-able until save is attempted. Improvement: save
with expected revision, 409 → "changed elsewhere, reload or save as new".

### 7. Persistence — GAP FOUND
Server persistence is solid (projects, revisions cap 20, run history,
session isolation). **Client draft persistence is MISSING in current
code**: grep shows localStorage only for the welcome flag; no autosave
draft, no `beforeunload` guard. Refresh/close with unsaved work loses
it, despite the Saved ✓/Unsaved indicator. This is the highest-value UX
fix found this stage. Improvement: debounced localStorage draft +
restore prompt on load + beforeunload when unsaved. Small, no backend.

### 8. Performance — PARTIALLY VERIFIED
Single JS bundle 594 KB raw / ~185 KB gzip (`frontend/dist` build
24 Dec 2026), no code-splitting/lazy routes; catalog copy, labs, and
exporters all in the initial chunk. Fine for desktop broadband; heavy
first load on phone. Canvas re-renders derive nodes/edges via useMemo;
no virtualization needed at 200-resource cap. Improvement: lazy-load
exporters + labs panel (dynamic import), keep canvas path lean. Measure
with G2 tester devices before bigger work.

### 9. Component modularity — DEBT CONFIRMED
`App.tsx` 1,249 lines holds shell, canvas, inspector, NSG/route/peering
editors, projects/shares/account panels. `main.py` 1,423 and `labs.py`
1,534 similarly. Pure modules are healthy (`edges.ts`, `topology.ts`,
exporters, simcore) and well tested; the shells are the debt.
Improvement: extract inspector editors per kind + header panels, one
slice per commit with full test gate (Phase 1 Option B plan, unchanged).

### 10. Extensibility — PARTIALLY VERIFIED
Registry v2 is the single type source backend-side, but frontend copy
(`catalogCopy.ts`), pricing mapping, and config schemas still live in
separate places — adding a playable service touches 4 sources (drift
risk from Stage 9). Canvas kinds are a closed union; new kind = edits in
store, App, topology, edges, copy. Improvement: generate frontend copy/
config from registry at build time; kind-plugin table for inspector
editors. Catalog breadth stays frozen until then (Phase 1 rule).

## Prioritized improvements (not implemented)

| # | Item | Value | Effort |
|---|---|---|---|
| 1 | Draft autosave + restore + beforeunload | Prevents silent work loss | S |
| 2 | Error boundary + catalog-load failure state | No blank page / empty palette mystery | S |
| 3 | Keyboard delete + group-move | Daily canvas speed | S–M |
| 4 | Validation summary panel (click → resource) | Find config errors fast | M |
| 5 | Save conflict check via revisions | Two-tab safety | M |
| 6 | Playhead ↔ node highlight sync | Traffic viz teaching value | M |
| 7 | Lazy-load exporters/labs | Phone first load | S |
| 8 | App.tsx / main.py slice extraction | Maintainability | M–L, incremental |
| 9 | Registry-generated frontend copy/config | Kill 4-source drift | M |
| 10 | Hierarchy click-to-highlight | Navigation | M |

Accessibility baseline is good: aria labels/pressed/expanded, focus-visible
outline, 48px phone targets, axe 0 critical/serious (R1/Stage 10 e2e).
Remaining a11y gap: canvas itself is pointer-first; keyboard-only resource
creation/selection path is UNVERIFIED.

## Gate

STAGE: 12 UX & Architecture Review
STATUS: PASS WITH LIMITATIONS (review only, nothing implemented)
EVIDENCE: HEAD 119b2ec; Vitest 74 PASS rerun; grep-verified gaps
  (no draft autosave, no error boundary, no keyboard delete)
KNOWN LIMITATIONS: production UI not re-verified; no G2 user evidence yet,
  so UX priorities are expert review, not user-validated
NEXT: Stage 13 Release Readiness
DECISION REQUIRED: Approve Stage 13? Fix draft-autosave (item 1) first?
