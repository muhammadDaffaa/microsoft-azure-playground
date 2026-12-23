# MVP Backlog — Networking Playground

Status: Phase 0 + simcore slice APPROVED by owner 23 Dec 2026 and implemented
(see checkboxes); later milestones remain PROPOSED. Order is dependency order. Each item ships
with tests + docs citation + capability-status update, or it does not ship.

## Milestone 0 — Truth & foundations (no user-visible feature)

- [x] M0.1 README/deployment docs reconciled with public VM reality; VM compose
  profile versioned as template (`docker-compose.public.yml`, no secrets);
  MCP exposure decided: private by default (allowlist), documented in README.
  CLOSED 23 Dec 2026 (B0): production source recovered via Pi->VM,
  153/153 files SHA-256 identical to repo HEAD `f82edcc`, catalog 93/47
  both sides, env names recorded; evidence
  `docs/audit/B0_PRODUCTION_SOURCE_RECOVERY_20261223.md`.
- [x] M0.2 `requirements.lock` pinned; non-root container + healthcheck.
  No GitHub Actions workflow (owner decision 23 Dec 2026: Muse GitHub App
  lacks `workflows` permission); `scripts/ci.sh` is the local CI gate
  (pytest + JSON validation + Docker build when a daemon is present).
- [x] M0.3 Project `schema_version` (current 3, B2) + validation + legacy upgrade
  (edges → visual connections with findings), API-compatible.
- [x] M0.4 Registry skeleton (`app/registry.py`, `GET /api/registry`): 93
  catalog types at honest status + 16 MVP network types with ports/capabilities.
- [x] M0.5 REST payload bound (512 KiB → 413) + per-IP/session rate limiting
  (writes 300/min, simulate/cost/run 120/min → 429), tested.

## Milestone 1 — Simulation core (headless, API-first)

- [x] M1.1 (slice) simcore package: topology validation, IPAM
  (IPv4/CIDR/overlap/allocation excluding Azure-reserved addresses).
- [x] M1.2 (slice) Routing: system/peering/gateway/UDR effective routes, LPM,
  UDR>BGP>system precedence, explanation trace. Effective-routes API landed
  with M1.6 (POST /api/diagnostics/effective-routes).
- [x] M1.3 (slice) NSG policy: five-tuple, defaults, subnet+NIC order,
  stateful return, evaluation trace.
- [x] M1.4 Traffic (23 Dec 2026): ICMP + TCP + DNS + HTTP requests, hop
  events, outcomes, loop/hop bounds, snapshot hash, deterministic replay.
  Run persistence to SQLite still pending (results carry snapshot hash +
  engine version; storing runs is a later slice).
- [x] M1.5 Registry MVP types (B1/B2, simcore-0.3.0) (VNet, Subnet, NIC, VM, Public IP, NSG, Route Table,
  Peering, VPN Gateway, LNG, VPN Connection, on-prem network/router/host,
  virtual appliance, Internet) with schemas/validation.
- [x] M1.6 API contracts (23 Dec 2026): diagnostics
  (ping/traceroute/effective-routes/nsg-trace/dns/tcp/http) over the same
  core, 422 findings on invalid topology, simulate-bucket rate limit;
  MCP extended with diagnostics_ping + diagnostics_effective_routes
  (read/simulate-only, 14 tools total).

## Milestone 2 — Workspace UI (parity + networking)

- [x] M2.1 TypeScript/React/Vite shell, React Flow canvas, Zustand store,
  command history (undo/redo), copy/paste/duplicate, zoom/pan/minimap,
  multi-select. Existing production UI untouched until gates pass.
- [x] M2.2 Nested containers (Region/VNet/Subnet/site), typed ports, connection
  validation UX with reasons, catalog palette with capability badges.
- [x] M2.3 Configure inspector from registry schemas (incl. NSG rule-table and
  route-table editors, default rules read-only).
- [x] M2.4 Simulate mode: run/pause/resume/stop/reset/step/speed, packet
  animation + inspector, event timeline, text twin.
- [x] M2.5 Troubleshoot mode: diagnostics panel + root-cause card.
- [x] M2.6 Parity gate: hierarchy setup, labs, regions, cost, projects,
  import/export, session isolation, 390px + desktop QA, console clean.
  Only then cut over the static bundle (reversible).
  Progress 23 Dec 2026: workspace project parity done (save-in-place,
  open/list, duplicate, delete, import/export, session isolation,
  390px QA); hierarchy setup/regions/cost parity done same day
  (setup chain + AWAF + rename/add + ALZ template, Region A/B with
  availability model + communication paths, Retail Prices baseline
  ESTIMATE; all persisted in the v3 project document). Labs parity
  done same day: all classic 5 predict-reveal scenarios in workspace
  Labs mode via the same backend scenario engine (objective, initial
  state, controls, predict-before-reveal, grading + log + debrief
  quiz/teach-back + facts/provenance, completion state). Honest
  limitation labelled in UI: scenario nodes are catalog services, not
  simcore topology — only virtual-network nodes load to the canvas
  (CIDR MISSING in scenario data, set in Inspector); other nodes stay
  panel-only. Final QA same day: Vitest 23, backend pytest 96,
  Playwright 4 (desktop flows, 390px no-overflow incl. Labs,
  console-clean asserted). Gate items: hierarchy PASS, labs PASS
  (with labelled limitation), regions PASS, cost PASS, projects PASS,
  import/export PASS, session isolation PASS, 390px+desktop PASS,
  console clean PASS. Cutover DONE 23 Dec 2026 (owner approved):
  / serves the workspace bundle, classic UI is the fallback at
  /classic, /workspace/ kept for existing links. Reversible by
  pointing / back at static/index.html.

## Milestone 3 — Labs for the seven MVP scenarios

1. Basic VNet connectivity — two VMs, two subnets, ping journey.
2. NSG blocking — deny rule identified by name/priority/scope.
3. NSG troubleshooting — fix rule, re-run, delivered; before/after snapshots.
4. Route table — UDR via appliance, route selection explained.
5. CIDR overlap — peering/VPN rejected with overlap shown.
6. Hub-and-spoke — non-transitive failure, then UDR+appliance success.
7. Hybrid VPN — tunnel state + gateway route propagation, prefix removal failure.

Each lab: objective, initial state, intentional mistake where applicable,
hints, validator over topology + fresh simulation, scoring, completion report.

## Explicitly after MVP

Azure Firewall rule evaluation, Private Endpoint/DNS depth in simcore,
Application Gateway/Load Balancer traffic behaviour, ASGs, service-tag UDRs,
IPv6, Bicep export, PNG/Markdown export, accounts/sharing, connected
read-only Azure mode, additional providers. Each needs its own approval.
