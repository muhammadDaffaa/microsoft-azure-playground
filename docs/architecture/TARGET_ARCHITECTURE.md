# Target Architecture

Status: PROPOSED (23 Dec 2026). Decision records: `docs/decisions/ADR.md`.

## Shape: modular monolith, extended — not replaced

The current FastAPI + SQLite + static-frontend monolith is suitable and is
extended. No microservices, no Kubernetes, no broker, no Redis. The two
structural changes are: (1) a pure simulation core package with no web
imports, (2) a modular TypeScript frontend replacing the single HTML file
behind parity gates.

```
Browser (TypeScript SPA: Build / Configure / Simulate / Troubleshoot / Labs)
  |  same-origin REST /api/*  (JSON contracts, schema_versioned)
FastAPI app (modular monolith)
  |-- api/            routes, request/response models, session scoping
  |-- catalog/        resource type registry (schemas, ports, capabilities)
  |-- simcore/        PURE: topology, IPAM, routing, NSG, DNS, traffic,
  |                   failure, events — no I/O, no clock, seeded only
  |-- engine.py       existing architecture what-if engine (retained)
  |-- labs/           scenario-as-data + validation/scoring
  |-- pricing.py      Retail Prices ESTIMATE (optional outbound)
  |-- mcp_api.py      MCP read/simulate surface over the same contracts
  `-- persistence     SQLite (projects, runs+snapshots, price cache)
```

Data flow for a simulation: client sends project snapshot + request →
server validates against catalog schemas → `simcore` computes the full
deterministic event sequence → response carries outcome, events, effective
routes/NSG traces as applicable, and a snapshot hash → client animates,
pauses, steps, and inspects locally over the returned events. Pause/step/speed
are presentation over a completed computation; re-running after an edit is a
new snapshot. This keeps one authoritative implementation of Azure behaviour
(server-side, unit-tested) and makes replay trivially identical.

## Component responsibilities

| Component | Owns | Must never |
|---|---|---|
| Catalog registry | Resource types, config schemas, ports, relationships, capability status, docs references | Contain behaviour code |
| Simcore | All network semantics and event generation | Import FastAPI/SQLite/network; read wall clock; use unseeded randomness |
| API layer | Validation, session isolation, persistence, contract versioning | Re-implement simulation rules |
| Frontend | Rendering, interaction, command history (undo/redo), animation over events | Decide connectivity outcomes |
| Labs | Objectives, initial state, hints, scoring over simcore results | Hard-code answer strings as validation |
| MCP | Read/simulate tools over the same contracts | Write projects, call Azure, accept credentials |

## Frontend direction

React + TypeScript + Vite; React Flow (`@xyflow/react`) for canvas primitives
(pan/zoom, minimap, handles/ports, selection, nested parent nodes); Zustand
for project/command state. Justification and the rejected alternatives
(extend vanilla, PixiJS/Canvas, Three.js) are in ADR-002. The existing UI
remains the production surface until the new workspace passes parity +
networking-MVP gates; cutover is a deliberate, reversible step (static bundle
swap), not a big-bang rewrite of backend or data.

Performance budget: 60 fps interaction at 200 nodes, no main-thread long task
> 50 ms during animation, transform/opacity-only motion, reduced-motion
honoured, 390px phone layout with canvas first and panels as sheets.

## Persistence direction

SQLite stays. Projects become versioned JSON documents
(`schema_version`, resources, connections, hierarchy, layout) with server-side
validation against the registry. Simulation runs store: request, snapshot
hash + snapshot (or diff), outcome, event log, engine version. Migration path
from current node/edge projects: import-time upgrade (nodes → resources,
edges → `visual-link` connections explicitly labelled non-semantic until the
user re-wires them as typed connections). Postgres is triggered only by
accounts/collaboration requirements, neither of which is approved.

## Provider extensibility

Simcore concepts are provider-neutral (network, subnet, interface, route,
policy, tunnel, endpoint); Azure types map onto them via the registry.
On-premises types ship in MVP as first-class citizens. A second cloud provider
would add registry entries + behaviour modules, not a core rewrite. This is
structure, not a roadmap commitment.

## Deployment direction

Single container (API + static bundle) as today; compose versioned in repo
for both private (Pi/LAN) and public (VM) profiles with environment-driven
flags (`PUBLIC_SESSIONS`, MCP allowlists) and no secrets in repo. CI adds:
frontend typecheck/build, simcore unit tests, contract tests, Docker build.
Deploy remains manual/approved; CI never deploys.
