# Implementation Plan & Roadmap

Status: Phase 0 + simcore slice APPROVED 23 Dec 2026 and implemented;
later phases await separate approval. No deployment performed. Estimates are relative size (S/M/L), not commitments;
no dates are promised in this stage.

## Roadmap (dependency order)

| Phase | Content | Size | Exit gate |
|---|---|---|---|
| 0 | Truth & foundations (M0): docs/deployment reconcile, lockfile, schema_version, registry skeleton, rate limits | M | Repo describes production truthfully; legacy projects import with findings |
| 1 | Simcore headless (M1): IPAM, routing, NSG, traffic, DNS, snapshots; MVP registry types; API + MCP contracts | L | Seven scenarios pass as API-level tests; deterministic replay proven |
| 2 | Workspace UI (M2): TS/React/React Flow, nested canvas, inspector, simulate/troubleshoot modes | L | Parity gate vs current UI + networking journeys J1–J4 on desktop + 390px |
| 3 | Labs (M3): seven scenario labs with validation/scoring | M | J5 journey passes; weak-area reporting works |
| 4 | Cutover + hardening: static bundle swap, CSP, observability, owner UAT | S | Reversible cutover; rollback = previous bundle |

Recommended first implementation milestone after approval: **Phase 0 + the
IPAM/routing/NSG slice of Phase 1** (headless, test-first), because every UI
decision depends on the event/contract shapes, and the core can be proven
against Microsoft Learn behaviour before any canvas work begins.

## Technical dependencies & decisions needed

- New frontend toolchain (Node, Vite, React, TypeScript, React Flow, Zustand,
  Vitest, Playwright) — major dependency addition, owner approval required
  (ADR-002). Backend stays Python/FastAPI/SQLite; no new services.
- Microsoft Learn behaviour verification at implementation time for: reserved
  subnet addresses, default NSG rules/service tags, route precedence,
  peering/gateway-transit flags, GatewaySubnet sizing. Registry entries carry
  citation + checked date; unverified detail stays `MISSING`.
- Icon coverage for new types (subnet/NIC/NSG/route table/peering/on-prem):
  official Azure icons where available under existing terms; generic glyphs
  otherwise — never third-party icon packs without licence check.
- Public deployment controls: rate-limit placement (app vs edge), MCP
  exposure decision, log retention. Owner decisions, recorded in ADR.

## Risks & mitigation

| Risk | Mitigation |
|---|---|
| Scope creep into full Azure emulation | Behaviour list is closed (`NETWORK_BEHAVIOR.md`); additions need docs + tests + approval |
| Frontend rewrite stalls / parity loss | Strangler approach: current UI stays live; cutover only at parity gate; backend/contracts first |
| Model teaches wrong Azure behaviour | Citation-per-behaviour, test-per-behaviour, `MISSING` honesty, scope labels in UI |
| Public abuse of anonymous writes/simulate | Caps exist; add rate limits + payload bounds in Phase 0 before new endpoints |
| SQLite ceiling under public load | Documented trigger for Postgres (accounts/collaboration); no premature migration |
| Dependency/toolchain burden (Node) | Single Vite app, locked deps, CI build; no micro-frontends, no SSR |
| Icon/licence or naming implying Microsoft endorsement | NOTICE + independent-lab label retained; terms re-verified before commercial use |
| Token/operating cost of agent-built increments | Headless core first, scenario tests as specification, small gated milestones |

## Working rules for implementation (owner's standing gates)

Validate end-to-end before owner review; report files/commits, behaviour
change, evidence, open items; validated code committed + pushed same phase
with remote HEAD verified; no data/secrets in commits; destructive or
public-exposure changes only on explicit approval; new write paths tested in
a non-production profile first.
