# Architecture Decision Records

Status: owner approved Phase 0 + simcore slice 23 Dec 2026 — ADR-001/003/
004/005/006/007 ACCEPTED for that scope; ADR-002 (frontend) remains
PROPOSED until the UI milestone is approved.

## ADR-001 — Extend the modular monolith; simulation core in Python

Context: FastAPI + SQLite + deterministic pure engine already works and is
tested; the gap is network semantics, not scale.
Decision: keep one deployable; add `simcore` as a pure Python package beside
the existing architecture engine; server computes full event sequences,
client presents them.
Alternatives: (a) TypeScript core in browser — instant local stepping and true
offline use, but duplicates validation/behaviour or forces a backend rewrite
and abandons the tested Python engine; (b) microservices per engine —
operational cost with no evidence of need.
Consequences: one authoritative behaviour implementation; stepping is over
precomputed events (pause/resume/speed are presentation); re-simulation after
edits is a local API call. Revisit if offline-PWA becomes a requirement.

## ADR-002 — New frontend: React + TypeScript + React Flow, strangler cutover

Context: single 107 KB HTML file with inline handlers cannot safely grow
nested containers, typed ports, zoom/pan/minimap, multi-select, undo/redo.
Decision: Vite + React + TypeScript; React Flow for canvas primitives;
Zustand for document/command state; existing UI stays production until the
parity + networking gate passes, then bundle swap (reversible).
Alternatives: (a) extend vanilla JS with modules — no toolchain, but we would
hand-build pan/zoom/handles/minimap/selection and keep weak typing for a
schema-heavy app; (b) PixiJS/Canvas — performance we do not need at hundreds
of nodes, worse accessibility/text twin; (c) Three.js — decoration, rejected
by product principles.
Consequences: Node toolchain + lockfile enter the repo and CI; frontend tests
become possible; migration risk contained by strangler approach.

## ADR-003 — Typed connections; visual links are non-semantic

Context: today edges are stored but ignored by simulation — a truth defect.
Decision: four relationship kinds (containment, association, connectivity,
visual); only the first three affect simulation; legacy edges import as
visual links with findings.
Consequences: wiring becomes meaningful and teachable; some legacy drawings
will show "no network semantics" until re-wired — honest over convenient.

## ADR-004 — Capability status gate for every resource type

Context: catalog breadth (93 rows) already outruns behaviour (47 playable).
Decision: VISUAL/CONFIGURABLE/CONNECTABLE/SIMULATABLE/DEPLOYABLE per type,
shown in UI; SIMULATABLE requires cited docs + passing tests.
Consequences: palette may look less "complete"; trust and learning value rise.

## ADR-005 — SQLite + versioned JSON documents; no Postgres yet

Context: anonymous-session, single-container deployment; no accounts or
collaboration approved.
Decision: keep SQLite; version project documents; store run snapshots/hashes.
Trigger to revisit: accounts, sharing, or measured write contention.
Consequences: simple ops; documented ceiling; migration path preserved by
schema versioning.

## ADR-006 — No Azure connection by default; IaC export before deployment

Context: product must work without a subscription; credentials raise the
security bar categorically.
Decision: simulation-only default; Bicep export (later) precedes any connected
mode; connected mode, if approved, is Entra ID + least-privilege + read-only
first, deployment behind explicit confirmation.
Consequences: zero credential risk in MVP; presales value via export, not apply.

## ADR-007 — MVP truth set includes gateway/appliance types

Context: master-prompt MVP list cannot simulate its own hub-spoke and hybrid
scenarios (no VPN gateway/LNG/connection/appliance).
Decision: add VPN Gateway, Local Network Gateway, VPN Connection, Public IP,
and a generic virtual appliance to MVP; Azure Firewall rule evaluation next.
Consequences: slightly larger MVP, but every scenario is truthfully simulatable.
