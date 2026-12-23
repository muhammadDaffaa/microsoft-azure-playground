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
  Run persistence done 23 Dec 2026: every successful
  `POST /api/diagnostics/*` result and every lab validation persists to
  SQLite `simulation_runs` (kind, request fields, topology, full result,
  snapshot hash, engine version, outcome, created_at), session-owner
  scoped like projects/designs, capped at the latest 100 runs/session,
  response gains `run_id`. `GET /api/simulation-runs?limit=` lists
  summaries, `GET /api/simulation-runs/{id}` returns detail incl.
  topology/request/result (404 for another session),
  `POST /api/simulation-runs/{id}/replay` re-executes the stored
  diagnostic/lab validation deterministically, persists the replay as a
  new run, and reports `replay_of` + `matches_original`
  (hash/outcome/events/checks/full result).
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
  / serves the workspace bundle.
  Classic UI removed entirely later the same day (23 Dec 2026, owner
  decision): app/static/index.html deleted, no classic fallback in /;
  legacy /classic and /workspace page URLs redirect to / (assets stay
  under /workspace/assets/*). / is workspace-only.
  app/static/icons/ + NOTICE.txt kept (official Azure icons, served at
  /static/icons/ for the workspace frontend).

## Milestone 3 — Labs for the seven MVP scenarios

Done 23 Dec 2026 (`app/labs.py` + API + workspace Labs UI with
run-history/replay; the classic 5 predict-reveal scenarios in Labs
mode are unchanged). `GET /api/mvp-labs` summaries,
`GET /api/mvp-labs/{id}` detail (objective, tasks, hints,
initial_topology, request, check labels/points; intentional mistake and
expected answers never exposed),
`POST /api/mvp-labs/{id}/validate {topology, answers?}` →
`{lab_id, passed, score, max_score, checks[{id,label,passed,detail,
points}], simulation, run_id, snapshot_hash, engine_version,
completion_report}`, persisted as a `simulation_runs` row with
kind `lab-validation`. Validator reuses simcore only (fresh simulation +
topology findings + effective routes); invalid topologies grade as
failed checks with an `invalid-configuration` simulation and findings,
not a crash — the CIDR-overlap lab starts invalid on purpose. Lab
resources are resolved in the submitted topology by initial-topology
structure (type, name, private IP, parent subnet/VNet CIDR, role via
parent/children/references/connections), not by exact resource id:
renaming or recreating resources on the canvas (new ids, changed names)
validates with the same score, the request and ID-based checks are
remapped to the resolved resources before the fresh simulation, and a
missing or ambiguous endpoint grades as failed checks rather than
guessing or crashing.

- [x] 1. `basic-vnet` — two VMs, two subnets, ping journey (delivered).
- [x] 2. `nsg-blocking` — denied by a named NSG rule; answers must
  identify rule name/priority/scope (compared against the fresh
  simulation trace, never stored/leaked).
- [x] 3. `nsg-troubleshooting` — same deny initially; passes when the
  fix delivers the ping.
- [x] 4. `route-table-udr` — appliance exists, UDR missing/unassociated;
  passes delivered via appliance + effective route is the UDR.
- [x] 5. `cidr-overlap` — overlapping peered VNets initially; passes
  when renumbered, peering valid, ping delivered.
- [x] 6. `hub-spoke` — non-transitive failure initially; passes
  delivered via hub appliance UDRs in both spokes.
- [x] 7. `hybrid-vpn` — tunnel connected, LNG prefix missing initially;
  passes delivered to the on-premises host with tunnel event + gateway
  route.

Each lab: objective, tasks, hints, initial state, intentional mistake
where applicable (internal only), validator over topology + fresh
simulation, scoring (100 points/lab), completion report. Initial and
solved states for all seven, renamed-id/name variants, and
missing/ambiguous-endpoint grading are covered in
`tests/test_simulation_runs_labs.py`.

## Explicitly after MVP

Azure Firewall rule evaluation, Private Endpoint/DNS depth in simcore,
Application Gateway/Load Balancer traffic behaviour, service-tag UDRs,
IPv6, Bicep export, PNG export, accounts/sharing, connected
read-only Azure mode, additional providers. Each needs its own approval.

Done after MVP (owner "lanjut" 23 Dec 2026): Markdown export;
application security groups in simcore (`simcore-0.4.0`: NIC `asg_ids`,
NSG rule `source_asg_ids`/`destination_asg_ids`, same-VNet validation,
registry type `azure.applicationSecurityGroup`) + eighth lab
`application-security-groups` with guided NIC-to-ASG membership control.

Done after MVP (owner "Go selesaikan" 23 Dec 2026, simcore-0.5.0):
Azure Firewall network-rule evaluation + lab
`azure-firewall-default-deny` (9 labs), Private Endpoint/DNS depth,
Application Gateway/Load Balancer health behaviour, service-tag UDRs
(modelled prefixes only; VirtualNetwork/Internet/AzureLoadBalancer tags
rejected in UDRs per Microsoft Learn), IPv6 dual-stack, Bicep export,
PNG export, official Azure service icons on workspace canvas/palette,
classic UI removed entirely (legacy `/classic` + `/workspace` redirect
to workspace-only `/`).
Done after MVP (owner priority 23 Dec 2026): optional handle+passphrase
accounts claiming the anonymous workspace (scrypt, server-side sessions,
cross-device login), revocable expiring read-only project share links with
copy-to-workspace, and connected read-only Azure snapshot import
(exported JSON only; VNet/subnet/NSG/NIC mapped, unsupported/MISSING
reported, no credentials/ARM calls/mutation). Live OAuth/ARM connected
mode and additional providers remain unimplemented and need separate
approval.

Evaluation follow-up (24 Dec 2026): share-link management is now exposed in
the workspace UI (list active/expired/revoked links for the saved project,
revoke with confirmation) over the existing owner-scoped list/revoke API.
Live deployment was not re-verified in this pass because the Azure VM was
unreachable; deploy + live check remain pending VM availability. Account
recovery, live OAuth/ARM connected mode, additional providers, catalog
expansion beyond 93, VM cost/budget/auto-shutdown, and public-promotion
licence review remain open decisions.
