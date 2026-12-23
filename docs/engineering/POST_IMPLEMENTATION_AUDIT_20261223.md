# Azure Playground — Post-Implementation Re-Audit (23 Dec 2026)

Report before coding. No deploy, no dependency install, no production change
made by this audit. Evidence: repo HEAD `f82edcc` (master), production
`/health` + homepage fetched 23 Dec 2026 ~11:42 WIB, test suite run locally.

## 1. Production vs repository reconciliation — discrepancy RESOLVED

- FACT: production now reports catalog **93 / playable 47**, scenarios 5,
  regions 60, MCP 14 tools, title "Azure Playground" — identical to repo
  after the 23 Dec 2026 redeploy to the VM data disk (snapshot `1c0beb6`
  content + CI-removal commit `f82edcc`, 153 files).
- The documented 103/53 vs 93/47 gap no longer exists; the six playable +
  four catalog-only entries were never in this repo and are not in
  production anymore. Which entries they were is MISSING (old build source
  not retained) and now moot.
- STALE DOCS to fix (Task 6, not yet edited): README "UNVERIFIED / open
  reconciliation" paragraph and MVP_BACKLOG M0.1 OPEN note still describe
  the 103-vs-93 gap. Both should be marked closed with the redeploy date.
- Deployed source = this repo tree; VM compose/env still not versioned
  verbatim (template `docker-compose.public.yml` only) — remaining gap.

## 2. Source-code health

- Backend: FastAPI monolith `app/main.py` (758 lines), `engine.py` (571,
  architecture what-if), `resource_config.py` (543), `mcp_api.py` (406),
  `regions.py`, `pricing.py`, `registry.py` (129). simcore pure package:
  topology/ipam/routing/nsg/dns/diagnostics/traffic (~1,300 lines), no web
  imports. Frontend: single static `app/static/index.html` (1,544 lines).
- Tests: **72 passed** (`pytest -q`, 2.95 s) across 12 files.
- DB: SQLite `designs`, `projects`, `scenario_runs` (+ `owner` session
  column); project documents `schema_version` 2 with legacy upgrade.
- API: 34 routes incl. catalog/registry/config-schemas/presets/regions/
  projects/designs/validate/simulate/scenarios/runs/cost + 7 diagnostics
  POSTs. MCP 14 read/simulate-only tools.
- Registry honesty verified: playable = VISUAL+CONFIGURABLE (not network
  SIMULATABLE), catalog-only = VISUAL; SIMULATABLE only on MVP network
  types backed by simcore.

## 3. Verified simulation functionality (implemented + tested)

| Area | Status | Evidence |
|---|---|---|
| IPAM IPv4/CIDR, reserved addrs, overlap | ✅ tested | test_simcore cidr/invalid/peering-overlap |
| Routing LPM, UDR>BGP>system, peering/gateway propagation | ✅ tested | test_simcore routing x2 |
| NSG five-tuple, priority, subnet+NIC order, stateful return | ✅ tested | test_simcore nsg x4 |
| ICMP ping basic VNet | ✅ tested | test_traffic scenario1 |
| NSG block → fix → delivered | ✅ tested | scenario2_3 |
| UDR via NVA appliance | ✅ tested | scenario4 |
| CIDR overlap invalid | ✅ tested | scenario5 |
| Hub-spoke non-transitive → appliance success | ✅ tested | scenario6 |
| Hybrid VPN tunnel + prefix propagation | ✅ tested | scenario7 |
| DNS (private zone/link) + HTTP composed | ✅ tested | test_dns_and_http |
| TCP connect + destination states | ✅ tested | test_tcp_and_destination_states |
| Deterministic replay + snapshot hash (SHA-256) | ✅ tested | test_determinism_replay_snapshot, engine `simcore-0.2.0` |
| Diagnostics API ping/traceroute/tcp/http/dns/effective-routes/nsg-trace | ✅ tested | test_diagnostics_api; live ping verified 23 Dec |

## 4. Remaining limitations / inaccuracies

- **UDP**: only an NSG protocol value; no UDP traffic probe in simcore.
  NETWORK_BEHAVIOR.md claims "UDP probe likewise" — INACCURATE, fix doc or
  implement. Not SIMULATABLE.
- **Failure injection**: node/AZ/tunnel-down exists in architecture engine
  (`engine.py`) and tunnel state in simcore, but no simcore inject API/UI;
  NETWORK_BEHAVIOR already marks failure-inject UI PROPOSED. Partial.
- **Run persistence**: diagnostics results carry snapshot hash + engine
  version but are not stored in SQLite (backlog M1.4 note). Replay =
  re-execute, not stored-event render.
- SIMULATION_ENGINE.md header still "Status: PROPOSED" although modules
  1–7 are implemented — stale.
- No Azure Firewall/AppGW/LB traffic behaviour, ASGs, service-tag UDRs,
  IPv6, Private Endpoint depth in simcore (documented after-MVP).
- Frontend has no nested VNet/Subnet containers, typed ports, NSG/route
  editors, packet inspector, or simcore diagnostics UI — diagnostics are
  API/MCP-only today. This is the missing workspace.

## 5. Frontend migration architecture (proposal, awaiting approval)

- Stack: React + TypeScript + Vite + React Flow + Zustand; Vitest unit,
  Playwright E2E. New `frontend/` dir; backend untouched; build output
  served as static bundle replacing `index.html` only after parity gate
  (backlog M2.6), reversible.
- State ownership: Zustand stores — `topologyStore` (nodes/edges/containers,
  undo/redo command history), `selectionStore`, `simulationStore` (event
  list + playhead; events are server-computed, client only plays them),
  `sessionStore` (projects/designs via existing API). Networking rules
  never duplicated client-side; validation calls `/api/validate` +
  diagnostics endpoints.
- Layout per Task 4: left catalog (search/categories/capability badges,
  drag-drop), center React Flow canvas (nested Region/VNet/Subnet group
  nodes, typed ports from registry, animated packet = f(event index)),
  right inspector (config schemas, IP settings, NSG rule-table + route
  editors, defaults read-only), bottom console (timeline, packet
  inspector, diagnostics, event detail), top modes Build/Configure/
  Simulate/Troubleshoot/Labs + Save/Export.

## 6. Backend API reuse plan (old → new mapping)

- Catalog/palette ← `GET /api/catalog`, `/api/registry`,
  `/api/config-schemas`; presets ← `/api/presets`; regions ← `/api/regions*`.
- Projects/designs CRUD + duplicate ← existing routes (session cookie
  isolation unchanged). Labs ← `/api/scenarios*`, runs ← `/api/runs`.
- Architecture simulate ← `POST /api/simulate`; network simulate/
  troubleshoot ← `POST /api/diagnostics/*` (ping/traceroute/tcp/http/dns/
  effective-routes/nsg-trace) — same event contract powers timeline +
  packet inspector. Cost ← `POST /api/cost`. No new backend endpoints
  required for the first vertical slice; run persistence is a later,
  separately-approved backend slice.

## 7. Dependency installation proposal (NOT installed)

react, react-dom, @xyflow/react, zustand (runtime); typescript, vite,
@vitejs/plugin-react, vitest, @playwright/test, eslint/prettier (dev).
Pinned via lockfile; Node toolchain needed on build machine only, runtime
stays static files in the existing container. Awaiting explicit approval.

## 8. Updated backlog (delta only)

- Close: M0.1 reconciliation OPEN note; README UNVERIFIED paragraph.
- Fix docs: SIMULATION_ENGINE status, NETWORK_BEHAVIOR UDP line.
- M1.5 registry MVP types/schemas — still open, prerequisite for typed
  ports + editors. M1.4 run persistence — open.
- M2.1–M2.6 workspace as written; M3 seven labs on new workspace.
- Add: UDP probe decision (implement or de-scope in docs).

## 9. Risk assessment

- Parity regression during frontend swap (mitigated: old UI stays live
  until M2.6 gate, reversible bundle swap).
- Scope creep into backend rewrite (guardrail: API reuse, no engine
  rebuild). Icon licence: public/commercial promotion still needs review.
- Single-container in-memory rate limits; anonymous-session abuse caps
  already in place. VM cost/auto-shutdown/budget still MISSING (owner).
- Docs claiming more than code (UDP case) — capability honesty gate per
  item, as backlog already requires.

## 10. First vertical-slice acceptance criteria

One lab end-to-end in the new workspace: Basic VNet connectivity.
Drag VNet + 2 subnets + 2 VMs from catalog → nested containers render →
configure IPs in inspector → Simulate ping → server events animate on
canvas with timeline + packet inspector (route + NSG decisions, drop
explanation) → step/pause/speed/reset work → save project, reload,
session isolation intact → Vitest + Playwright green, 390px + desktop QA,
old UI still reachable until parity gate. No backend change.
