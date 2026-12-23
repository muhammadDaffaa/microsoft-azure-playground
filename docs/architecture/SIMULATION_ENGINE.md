# Simulation Engine Design

Status: IMPLEMENTED in `app/simcore` (engine `simcore-0.3.0`, 23 Dec 2026;
B1 defects D1-D7 + UDP fixed, tests/test_simcore_defects.py). The engine
is the product; the canvas is a view.

## Principles

- **Deterministic discrete-event core**, pure functions over a serialisable
  snapshot: `simulate(snapshot, request, seed) -> { outcome, events[], traces }`.
  No I/O, no wall clock, no unseeded randomness, no rendering imports.
- **Explainable**: every event carries the rule/route/state that decided it.
- **Snapshot-bound**: each run records snapshot hash, engine version, and
  request. The snapshot hash covers topology + request + engine version, so
  a behaviour change invalidates old hashes instead of reusing them. Editing the topology never mutates a
  past run; replay re-executes or re-renders the stored events identically.
- **Honest scope**: behaviour exists only where documented in
  `NETWORK_BEHAVIOR.md` with Microsoft Learn citations; everything else
  returns `Invalid configuration` / `MISSING` findings, never a guessed outcome.
- The existing architecture what-if engine (`app/engine.py`) is retained for
  AZ/attack/labs and is a separate module; the two engines share the event-log
  presentation contract, not semantics.

## Modules (simcore)

1. **Topology** — builds the effective graph from containment, associations,
   connectivity; validates structure; derives interfaces and boundaries.
2. **Resource state** — power state, tunnel state, AZ/zone health inputs;
   state transitions only via explicit injects (failure/recovery).
3. **IP addressing (IPAM)** — IPv4 validation, CIDR math, subnet membership,
   allocation + conflict detection, overlap detection across VNet/on-prem.
4. **Routing** — effective route table per subnet/NIC: system routes,
   peering routes, gateway-propagated routes (incl. gateway transit into
   spokes), UDRs; longest-prefix match; same-prefix precedence
   UDR > BGP > system, with the Azure exception that BGP never overrides a
   system/peering VirtualNetwork route; next-hop resolution
   (VirtualNetwork, VirtualAppliance — same/peered VNet only,
   VirtualNetworkGateway, Internet, None); route-selection explanation
   trace.
5. **Security policy** — NSG evaluation (five-tuple, priority, first match,
   defaults, subnet+NIC order by direction, per-VNet VirtualNetwork/Internet
   service tags, appliance inbound+outbound evaluation for forwarded
   traffic, stateful return traffic for established flows); later Azure
   Firewall rule collections.
6. **DNS** — Azure-provided vs custom servers, private DNS zone links and
   records (modelled), resolution trace; failure modes named.
7. **Traffic** — request execution: ICMP, TCP connect, UDP probe, composed
   HTTP (DNS + TCP + modelled response); hop-by-hop events; drop reasons.
8. **Failure & recovery** — injects (node down, AZ down, tunnel down) applied
   to a snapshot copy; recovery is a new run, history preserved.
9. **Events & timeline** — the single ordered event stream powering animation,
   timeline, packet inspector, text twin, scoring, and tests.

## Event contract

```jsonc
{
  "seq": 7,
  "t_logical": 7,                    // logical step, not wall time
  "kind": "nsg-evaluation",          // route-selection | nsg-evaluation | hop |
                                     // dns | tunnel | drop | delivered | ...
  "from_resource": "subnet-web", "to_resource": "nic-vm-b",
  "packet": { "protocol": "icmp", "src": "10.0.1.4", "dst": "10.0.2.4",
              "src_port": null, "dst_port": null },
  "evaluated": { "nsg": "nsg-app", "scope": "subnet-inbound",
                 "rule": { "name": "DenyWeb", "priority": 100, "action": "Deny" } },
  "decision": "deny",
  "explanation": "Inbound subnet NSG evaluated before NIC NSG; rule DenyWeb (100) matches 10.0.1.0/24 -> any, first match wins.",
  "resulting_state": "dropped"
}
```

Outcomes: `delivered`, `denied` (rule named), `no-route`, `dns-failure`,
`invalid-configuration`, `destination-unavailable`, `timeout`. Where Azure
behaviour distinguishes explicit deny from silent drop, the model documents
which outcome maps to which case in `NETWORK_BEHAVIOR.md`; ICMP specifics
(e.g. Azure Load Balancer probe source, default rules) are modelled only as
documented.

## Execution & presentation split

Server computes the full event sequence for a request (bounded: hop limit,
loop detection with named cycle). Client plays/pauses/steps/speeds through
events; packet position is a pure function of event index. Troubleshoot
diagnostics (ping/traceroute/effective routes/NSG trace/DNS/TCP) are views
over the same computation — traceroute is the hop subsequence, effective
routes is the routing module's table, NSG trace is the policy module's record.

## Determinism & testing hooks

Identical snapshot + request + seed ⇒ byte-identical event sequence (asserted
in tests). Tie-breaking is explicit (e.g. equal routes resolved by documented
precedence, then stable id order). Every behaviour in `NETWORK_BEHAVIOR.md`
maps to at least one unit test; scenario labs assert outcomes through the
same public `simulate` entry point the UI uses.
