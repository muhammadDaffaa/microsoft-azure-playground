# Phase 5 — Network Simulation MVP (24 Dec 2026)

Status: PASS WITH LIMITATIONS. Not deployed (production stays R1
`f32251b`; Phase 2+3+4+5 batch on Alex approval).

## Already verified before this phase

Deterministic simcore (NSG priority/default/stateful, subnet+NIC scopes,
routing/UDR/peering non-transitive, firewall, private endpoint/DNS,
AppGW/LB, IPv6), hop trace + playback, decision vocabulary mapping
(Phase 2), result card plain language (R1).

## Shipped this phase

- **Unsupported scenario is explicit**: unknown request kind returns
  outcome `unsupported-scenario` / decision `UNSUPPORTED_SCENARIO`
  (previously silently simulated as TCP). Supported kinds:
  ping/tcp/udp/dns/http. Engine bumped `simcore-0.6.0`.
- **Structured result summary** on every simulation result:
  source, destination, kind, protocol, destination_port,
  evaluated_routes, evaluated_rules (direction+scope+rule),
  deciding_rule (the deny that decided, with priority), decision,
  limitations. Derived from the event trace, deterministic.
  `NETWORK_ALLOWED` never claims application connectivity
  (`application_outcome` separate, Phase 2).
- **Traffic overlay honesty**: canvas test-path edge animates only when
  outcome is `delivered`; denied/no-route shows a static `⛔ <outcome>`
  label. Denied results never animate as success.
- **Acceptance set locked** in `tests/test_phase5_simulation.py` (7 tests):
  allow TCP 443 + summary fields; subnet-NSG deny with decisive rule
  named and removal flipping the result (port-specific); priority
  lower-number-wins both ways; NIC-level NSG deny after subnet allow;
  missing route (hub-spoke non-transitive) denied with reason;
  unsupported kind; indeterminate missing destination.

## Evidence

- pytest **157 PASS** (150 + 7 new), Vitest **71 PASS** (70 + 1 new),
  frontend build PASS.

## Known limitations

- Route-table association + VNet peering canvas UI still missing
  (simcore supports; Phase 6 candidate).
- Managed Disk is an OS-disk field, not a resource model (Phase 4 note).
- Catalog-only behaviour stays MISSING, never simulated.
- Full `api/` split of `main.py` still deferred.
