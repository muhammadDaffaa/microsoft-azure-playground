# Test Strategy

Status: PROPOSED (23 Dec 2026). Rule: a behaviour is `SIMULATABLE` only when
its tests pass in CI. Health checks are not validation; the changed path is
exercised end-to-end before handover.

## Layers

- **Simcore unit tests (pytest)** — pure functions, no server. The bulk of
  correctness lives here; each test names the Microsoft Learn behaviour it encodes.
- **Contract/API tests (pytest + httpx)** — validation errors, session
  isolation, snapshot/replay, bounds, import upgrade.
- **Frontend tests (Vitest + Testing Library)** — store/commands (undo/redo,
  copy/paste), schema-form rendering, timeline/packet state as function of events.
- **E2E (Playwright)** — the seven MVP scenarios through the real UI at
  desktop + 390px, console-clean assertion, save/reopen roundtrip.
- **Regression** — existing 38 test functions (engine/API/MCP/regions/pricing/
  config/links/sessions) keep passing; architecture labs unchanged in outcome.

## Minimum simcore cases (master-prompt list, mapped)

1. Valid IPv4/CIDR math; reserved subnet addresses excluded from allocation.
2. Invalid subnet (outside VNet, sibling overlap, bad prefix) rejected with reason.
3. Overlapping VNet/on-prem address spaces rejected for peering/VPN.
4. Same-VNet cross-subnet ping delivered; event sequence asserted hop by hop.
5. NSG inbound deny (custom rule) — rule named, NIC NSG not evaluated.
6. NSG inbound allow overriding DenyAllInBound; default AllowVnetInBound path.
7. NSG outbound deny (NIC-first order asserted).
8. NSG priority: lower number wins; duplicate priority+direction rejected.
9. NIC + subnet NSG both must allow (four combinations).
10. UDR selection: LPM beats broader system route; same-prefix UDR > BGP > system.
11. Missing route (None next hop / no propagation) → `no-route` with trace.
12. Invalid peering (overlap, one-sided flags, gateway-transit misuse) findings.
13. Hub-spoke: non-transitive failure, then UDR + appliance + forwarded-traffic success.
14. Hybrid: LNG prefix propagation, tunnel-down failure, BGP advertisement toggle.
15. Pause/resume/step are presentation over stored events (frontend test:
    state at event k identical via play, step, and scrub).
16. Deterministic replay: same snapshot+request+seed ⇒ identical events + hash;
    edited topology does not mutate stored run.
17. Persistence: project save/load/import/export roundtrip incl. schema upgrade
    of a legacy node/edge project.
18. Undo/redo + copy/paste/duplicate restore exact prior document state.
19. Import/export: unknown type → visual placeholder + finding; oversized/
    malformed import rejected safely.
20. Regression: existing labs/presets/cost/regions/MCP outcomes unchanged.

Plus: DNS private-zone link success/failure, TCP listening vs refused port,
IP conflict detection, loop detection bound, stateful return traffic,
service-tag evaluation (VirtualNetwork/Internet/AzureLoadBalancer).

## QA gates per milestone

- CI: pytest, frontend typecheck + Vitest, Playwright smoke (MVP scenarios),
  JSON/schema validation, Docker build, dependency scan. No deploy from CI.
- Manual/device: owner phone UAT on the real deployment (390px), desktop
  check, reduced-motion check, keyboard-only path for build→simulate.
- Evidence in the change report: files/commits, behaviour change, test output,
  screenshots where visual, open items. No silent changes.
