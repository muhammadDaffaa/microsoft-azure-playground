# Azure Playground — Phase 1 Product & Architecture Remapping

Status: APPROVED by Alex 24 Dec 2026 23:05 WIB; canonical target.
Basis: Phase 0 audit (PASS WITH LIMITATIONS), repo HEAD `3e10b8b`,
production footer/GitHub HEAD at R1 deploy `f32251b`.
This document does not implement anything. On approval it becomes the
canonical target and supersedes the stale PROPOSED parts of
`docs/architecture/TARGET_ARCHITECTURE.md` (23 Dec 2026), which predates
the React cutover, accounts/sharing, Manage shares, and R1.

## 1. Recommendation in one line

**Option B — incrementally refactor the existing modular monolith.**
Preserve simcore, schema v3 projects, session isolation, labs, R1 UX, and
exports; fix the governance model, registry truth, and module boundaries
in small verified slices. No rebuild, no microservices, no new catalog
breadth until the foundation is accurate.

## 2. Options compared

| Criterion | A. Preserve as-is | B. Incremental refactor (recommended) | C. Rebuild selected components |
|---|---|---|---|
| Evidence fit | Ignores Phase 0 gaps: Tenant/RBAC/Policy model PARTIAL, monolith files (`app/main.py` 1,356 lines, `app/labs.py` 1,418, `frontend/src/App.tsx` 1,062) | Keeps verified assets: pytest 144 PASS, Vitest 60 PASS, simcore-0.5.0, 9 labs, R1 journey 100/100 in production | Discards tested behaviour to re-earn it; no evidence current core is wrong |
| Risk | Debt register stays stale; catalog/config/pricing/copy drift grows with every service added | Migration risk contained per slice; schema v3 documents keep loading | Highest regression + truth risk; long period with two truths |
| Cost | Lowest now, highest later | Medium, spread over gated phases | Highest; delays D1 product promise and G2 tester value |
| Verdict | REJECT as a strategy (fine as a pause) | **ADOPT** | REJECT |

What would change this: measured evidence that simcore semantics or the
schema v3 document model cannot express a required scenario, or sustained
multi-user write contention on SQLite. Neither is verified today.

## 3. Target architecture blueprint

Shape unchanged: one deployable modular monolith. Boundaries become
explicit packages instead of large files; behaviour stays server-side and
deterministic (0-token runtime preserved).

```
Browser — React + TypeScript + Vite + React Flow + Zustand
  Learn / Build / Test (R1) · canvas · inspector · playback over events
        | same-origin REST /api/* (versioned JSON contracts)
FastAPI modular monolith (single container, Caddy in front)
  api/          routes, request/response models, session/account scoping
  catalog/      resource type registry v2 (schema, ports, capabilities)
  governance/   tenant/MG/subscription/RG model, RBAC vs Policy scopes
  simcore/      PURE deterministic engines (existing package, retained)
  labs/         scenario-as-data, validator, scoring (split from labs.py)
  exports/      JSON / Markdown / Bicep / PNG generators
  pricing.py    Retail Prices ESTIMATE (existing, retained)
  connected.py  snapshot import only (no credentials, no ARM calls)
  mcp_api.py    read/simulate MCP surface over the same contracts
  persistence   SQLite: projects, runs+snapshots, accounts, shares,
                price cache (existing tables, additive migrations only)
```

Boundary rules (unchanged from ADR-001/003/004, now enforced by layout):

- Catalog owns type truth; it contains no behaviour code.
- Simcore owns all network semantics; no FastAPI/SQLite/network/clock
  imports, no unseeded randomness. Frontend never decides connectivity.
- API layer validates, scopes, persists; it never re-implements rules.
- Frontend owns rendering, interaction, command history (undo/redo),
  and animation over server-computed events.
- Labs validate structurally over topology + fresh simulation, never by
  hard-coded answer strings (rename-robust validator retained).
- MCP stays read/simulate-only; no writes, no Azure calls, no credentials.

Refactor order is by pain, not by aesthetics: `app/main.py` splits into
`api/` route modules first (largest blast radius), then `app/labs.py`
into `labs/`, then `App.tsx` into canvas/inspector/panels. Each split is
behaviour-preserving with the full test suite green before and after.

## 4. Product modules (target)

| Module | Target state | Phase |
|---|---|---|
| A. Hierarchy Explorer | Tenant (non-deployable root, not a resource) → Management Groups → Subscriptions → Resource Groups → Resources; expandable tree, inventory, selection syncs canvas + inspector | 2–3 |
| A2. Governance scopes | RBAC assignment inheritance and Azure Policy assignment/effect inheritance modelled as separate scope chains; neither conflated with resource containment or network dependency. Exact semantics verified on Microsoft Learn before coding | 2 |
| B. Architecture Canvas | Existing React Flow canvas + general undo/redo command history, multi-select verified, typed relationship rendering (governance / containment / connectivity / dependency visually distinct) | 3 |
| C. Resource Catalog | Registry v2 (section 6); 93 services stay, capability labels stay honest; breadth frozen until registry v2 lands | 2 |
| D. Configuration Engine | Schema-driven forms from registry v2 for VM/NIC/VNet/Subnet/NSG first; Managed Disk becomes a real resource model, not a `disk_type` choice | 4 |
| E. Network Simulation | Existing simcore + decision vocabulary mapping (section 7); allow/deny/priority/subnet-NSG/NIC-NSG/missing-route/unsupported acceptance set | 5 |
| F. Traffic Visualization | Existing playback/trace retained; highlight follows the evaluation trace exactly; denied results never animate as success | 5 |
| G. Validation | Existing topology validation retained, separated from simulation; findings carry code, severity, resource, fix hint | 2–5 |
| H. Learning Engine | Existing 9 labs + 5 scenarios retained; new scenarios only on verified behaviour | 7 |
| I. Future | Cost/Bicep/snapshot-import exist; Terraform, Policy evaluation, live ARM/OAuth, collaboration remain PARK pending separate approval | 8 |

## 5. Data model

### 5.1 Project document: schema v3 retained, v4 proposed additively

Current schema v3 (`resources[] + connections[] + layout`, hierarchy,
setup, regions) is VERIFIED in production and is not broken. Phase 2
proposes schema v4 only for what v3 cannot express:

- `governance`: tenant id, management-group tree, subscriptions,
  resource groups, RBAC assignments, policy assignments — as scope
  objects, not canvas resources.
- Typed `relationships[]` replacing ambiguous edges: `containment`,
  `association`, `connectivity`, `dependency`, `visual` (ADR-003).
  Visual links never affect simulation.
- Resource instances gain `scope` (resource-group id) and optional
  `arm_id`-shaped identity for import/export fidelity; identity is
  modelled, never a real Azure resource id claim.

Migration: v3 → v4 import-time upgrade, lossless, with a round-trip test
(v3 load → v4 save → topology/config/layout identical). v1/v2 legacy
handling is verified and documented before any change; no silent
conversion. Server rejects unknown schema versions with 422 (existing
behaviour retained).

### 5.2 Persistence

SQLite stays (ADR-005). Trigger to revisit Postgres: measured write
contention or approved real-time collaboration — accounts/sharing alone
did not trigger it and are already live. All migrations additive;
backups before deploy (existing practice). Simulation runs keep storing
request, topology snapshot, result, snapshot hash, engine version;
replay must keep returning `matches_original=true`.

## 6. Resource schema proposal (registry v2)

One registry entry per type becomes the single source that generates or
validates the four current per-service sources (catalog row, config
schema, pricing mapping, frontend copy) — the drift risk named in
Phase 0. Registry version bumps 1 → 2; `GET /api/registry` keeps serving
v1 shape until the frontend migrates, then v1 is retired in one release.

```jsonc
{
  "type": "azure.networkSecurityGroup",
  "provider": "azure",
  "arm_type": "Microsoft.Network/networkSecurityGroups", // null if none
  "display_name": "Network Security Group",
  "category": "Networking",
  "capabilities": ["VISUAL", "CONFIGURABLE", "CONNECTABLE", "SIMULATABLE"],
  "parent_scope": "resourceGroup",        // tenant|managementGroup|
                                          // subscription|resourceGroup|resource
  "containment": { "can_contain": [], "contained_by": ["azure.resourceGroup"] },
  "relationships": [
    { "kind": "association", "port": "associate-subnet",
      "accepts": ["azure.subnet"] },
    { "kind": "association", "port": "associate-nic",
      "accepts": ["azure.networkInterface"] }
  ],
  "config_schema": [ /* field defs: key,label,type,default,constraints,
                        help,docs — server validates, client renders */ ],
  "default_config": { "rules": [] },
  "validation_rules": ["nsg.rule.priority.uniquePerDirection"],
  "simulation": { "module": "simcore.nsg",
                  "scope_doc": "docs/architecture/NETWORK_BEHAVIOR.md#nsg" },
  "pricing": { "meter": null, "status": "MISSING" },
  "deployment": { "bicep_type": "Microsoft.Network/networkSecurityGroups",
                  "status": "export-only" },
  "copy": { "purpose": "…", "analogy": "…" },
  "docs": [{ "title": "…", "url": "https://learn.microsoft.com/…",
             "checked_at": "2026-12-24" }]
}
```

Rules: catalog-only types keep synthetic `azure.catalog.*` ids with
`arm_type: null` and behaviour MISSING until docs-validated; SIMULATABLE
requires cited Microsoft Learn behaviour + passing tests (ADR-004);
pricing MISSING is shown, never invented; every entry carries a docs
reference with checked date or is explicitly MISSING.

## 7. Simulation architecture

Existing pipeline retained: topology → validation findings → route
selection (system/UDR/peering/gateway, longest-prefix) → NSG evaluation
(subnet + NIC, priority, defaults, stateful return) → firewall/LB/AppGW/
DNS/PE stages where modelled → deterministic event trace + snapshot hash.

Phase 5 adds only the contract surface the master prompt requires:

- Decision vocabulary mapped at the API boundary, engine internals
  unchanged: `NETWORK_ALLOWED`, `NETWORK_DENIED`, `INDETERMINATE`
  (missing information named), `UNSUPPORTED_SCENARIO` (unsupported
  behaviour/resource named). Application outcome (listening port, probe
  health, HTTP status) stays a separate field — network-allowed never
  claims application connectivity.
- Every result carries source, destination, protocol, port, evaluated
  route, evaluated rules with matching priority, decision, explanation,
  and simulation limitations (most already present; gaps closed by test).
- Acceptance set locked before coding: allow, deny, rule-priority,
  subnet-NSG, NIC-NSG, missing-route, unsupported — deterministic
  scenarios with expected results, run in CI.

## 8. Current vs target gap matrix

| Area | Current (Phase 0 evidence) | Target | Gap size |
|---|---|---|---|
| Governance model | MG→Sub→RG→Region; Tenant = root MG; RBAC/Policy inheritance MISSING | Tenant root + separate RBAC/Policy scope chains | Large — Phase 2 |
| Canvas | Verified core; delete-undo only; multi-select UNVERIFIED | General undo/redo, verified multi-select, typed edges | Medium — Phase 3 |
| Catalog/registry | 93 types, registry v1, synthetic catalog ids, 4 drift-prone sources | Registry v2 single source, ARM types where verified | Medium — Phase 2 |
| Config | 47 schemas; Managed Disk is a field, not a resource | Schema-driven forms; disk/NIC first-class | Medium — Phase 4 |
| Simulation | Verified scoped; decision vocabulary differs | Mapped vocabulary + locked acceptance set | Small — Phase 5 |
| Traffic viz | Verified playback/trace | Trace-faithful highlight audit | Small — Phase 5 |
| Validation | Verified scoped | Findings contract (code/severity/fix) everywhere | Small — Phase 2 |
| Learning | 9 labs verified | Scenarios only on verified behaviour | Small — Phase 7 |
| Code boundaries | `main.py` 1,356 / `labs.py` 1,418 / `App.tsx` 1,062 lines | `api/`, `labs/`, frontend component split | Medium — Phases 2–3 |
| Docs truth | Debt register stale (23 Dec); target arch PROPOSED pre-R1 | Reconciled register; this doc canonical on approval | Small — Phase 2 |
| Ops | VM size/cost/budget/auto-shutdown MISSING; CI workflows permission blocked; PR #1 open | Alex decisions + permission; CI green on master | External — owner Alex |
| Product proof | G2 two non-IT testers open; D1 promise due 27 Dec 2026 | Tester evidence feeds Phase 3 priorities | External — owner Alex |

## 9. Module dependency map

```
frontend (canvas/inspector/playback)
  └─> api contracts ─> api/ ─┬─> catalog/registry v2 ─> config schemas
                             ├─> governance/ ─> scope chains (RBAC, Policy)
                             ├─> simcore/ (pure) ─> events + decision
                             ├─> labs/ ─> simcore + registry
                             ├─> exports/ ─> registry (Bicep types)
                             ├─> pricing ─> registry pricing map
                             ├─> connected (snapshot import) ─> registry
                             ├─> mcp_api ─> same contracts (read/simulate)
                             └─> persistence (SQLite)
simcore depends on: nothing above it. Registry depends on: docs citations.
Labs depend on simcore; simcore never depends on labs.
```

## 10. Technology decision record (Phase 1)

| ID | Decision | Status |
|---|---|---|
| TDR-01 | Option B incremental refactor; modular monolith retained | PROPOSED (this doc) |
| TDR-02 | React/TypeScript/React Flow/Zustand frontend (ADR-002, now implemented + R1 live) | ACCEPTED by evidence |
| TDR-03 | SQLite + versioned JSON documents; Postgres only on measured contention/collaboration | ACCEPTED (ADR-005) |
| TDR-04 | Schema v4 additive for governance + typed relationships; v3 lossless migration | PROPOSED |
| TDR-05 | Registry v2 single source; catalog breadth frozen until it lands | PROPOSED |
| TDR-06 | Decision vocabulary mapped at API boundary; engine internals unchanged | PROPOSED |
| TDR-07 | No live ARM/OAuth, no credentials; snapshot import + Bicep export only | ACCEPTED (ADR-006) |
| TDR-08 | Deterministic 0-token runtime; any LLM feature needs explicit new approval | ACCEPTED (standing rule) |

## 11. MVP scope (next increment: "Foundation R2")

In scope, in order: (1) debt-register + docs reconciliation,
(2) registry v2 + generated/validated per-service sources,
(3) governance model + schema v4 migration, (4) `api/` split,
(5) decision-vocabulary mapping + acceptance set.
Out of scope: new catalog services, Terraform, Policy evaluation engine,
live ARM, collaboration, account recovery, Bahasa Indonesia toggle
(D4 PARK), public-promotion licence review. Each needs its own gate.

## 12. Prioritized backlog

P0 (Phase 2): registry v2; governance scope model (Learn-verified);
schema v4 + migration tests; findings contract; debt register reconcile.
P1 (Phases 3–5): undo/redo command history; multi-select verification;
`labs/` + frontend component split; Managed Disk resource model;
decision vocabulary + acceptance scenarios; trace-highlight audit.
P2 (Phases 6–8): advanced networking only with docs+tests per feature;
new labs on verified behaviour; Terraform/Policy/collaboration only
after separate approval and value evidence.
External (Alex): D1 product promise (due 27 Dec 2026), G2 testers,
VM size/cost/budget/auto-shutdown, GitHub workflows permission, PR #1
close, keep-public/private/pause verdict (office rows 29–32).

## 13. Risks

- Schema v4 migration corrupts saved projects → lossless round-trip
  tests + backup + v3 read support retained one release.
- Governance semantics modelled from memory → Microsoft Learn citation
  per rule before coding; unverified rule ships as MISSING, not guessed.
- Refactor splits introduce regressions → behaviour-preserving slices,
  full pytest/Vitest/Playwright/axe gate per slice, one commit per slice.
- Scope creep into catalog breadth → breadth frozen in TDR-05.
- Footer/GitHub HEAD drift on doc-only pushes → batch pushes with the
  next deploy or accept one-commit docs lag explicitly.

## 14. Approval gate

```
PHASE: 1 Product & Architecture Remapping
STATUS: PASS WITH LIMITATIONS (design only; nothing implemented)
OBJECTIVE: target blueprint, gap matrix, schema/simulation design,
  Option A/B/C decision, MVP scope, prioritized backlog
COMPLETED WORK: this document; evidence from Phase 0 audit + repo HEAD 3e10b8b
EVIDENCE: docs/architecture/PHASE1_REMAPPING_20261224.md;
  pytest 144 PASS / Vitest 60 PASS (Phase 0 run, unchanged since)
VALIDATION RESULTS: design consistent with verified current state;
  governance semantics still to verify on Microsoft Learn in Phase 2
KNOWN LIMITATIONS: D1/G2/VM-ops/CI items are Alex/external, not design;
  schema v4 + registry v2 are proposals until Phase 2 tests exist
RISKS: migration, unverified governance rules, refactor regression (sec. 13)
NEXT RECOMMENDED PHASE: Phase 2 Foundation & Data Model
  (registry v2 + governance + schema v4, tests first)
DECISION REQUIRED: Approve Phase 2? Or D1/G2 first?
```

STOP. No Phase 2 work without explicit approval.
