# MVP Backlog — Networking Playground

Status: PROPOSED (23 Dec 2026). Order is dependency order. Each item ships
with tests + docs citation + capability-status update, or it does not ship.

## Milestone 0 — Truth & foundations (no user-visible feature)

- M0.1 Reconcile README/deployment docs with public VM reality; version VM
  compose profile (no secrets); decide + document MCP exposure.
- M0.2 Dependency lockfile, non-root container, healthcheck.
- M0.3 Project `schema_version` + import validation + legacy upgrade path
  (edges → visual links with findings).
- M0.4 Resource type registry skeleton (types, schemas, ports, capabilities)
  with existing 47 playable + 46 catalog-only migrated at honest status.
- M0.5 REST payload bounds + rate limiting for public deployment.

## Milestone 1 — Simulation core (headless, API-first)

- M1.1 simcore package: topology builder, IPAM (IPv4/CIDR/overlap/allocation).
- M1.2 Routing: system/peering/gateway/UDR effective routes, LPM, precedence,
  explanation trace; `GET effective-routes` contract.
- M1.3 NSG policy: five-tuple, defaults, subnet+NIC order, stateful return,
  evaluation trace.
- M1.4 Traffic: ICMP + TCP + DNS requests, hop events, outcomes, loop/hop
  bounds, snapshot hash + run persistence, deterministic replay.
- M1.5 Registry MVP types (VNet, Subnet, NIC, VM, Public IP, NSG, Route Table,
  Peering, VPN Gateway, LNG, VPN Connection, on-prem network/router/host,
  virtual appliance, Internet) with schemas/validation.
- M1.6 API contracts: validate topology, simulate request, diagnostics
  (ping/traceroute/effective-routes/nsg-trace/dns/tcp) over the same core;
  MCP tools extended read/simulate-only.

## Milestone 2 — Workspace UI (parity + networking)

- M2.1 TypeScript/React/Vite shell, React Flow canvas, Zustand store,
  command history (undo/redo), copy/paste/duplicate, zoom/pan/minimap,
  multi-select. Existing production UI untouched until gates pass.
- M2.2 Nested containers (Region/VNet/Subnet/site), typed ports, connection
  validation UX with reasons, catalog palette with capability badges.
- M2.3 Configure inspector from registry schemas (incl. NSG rule-table and
  route-table editors, default rules read-only).
- M2.4 Simulate mode: run/pause/resume/stop/reset/step/speed, packet
  animation + inspector, event timeline, text twin.
- M2.5 Troubleshoot mode: diagnostics panel + root-cause card.
- M2.6 Parity gate: hierarchy setup, labs, regions, cost, projects,
  import/export, session isolation, 390px + desktop QA, console clean.
  Only then cut over the static bundle (reversible).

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
