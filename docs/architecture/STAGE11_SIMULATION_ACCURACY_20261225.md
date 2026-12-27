# Stage 11 — Simulation Accuracy Review (25 Dec 2026)

Status: PASS WITH LIMITATIONS. Read-only review + executed probes; no
engine code changed. Engine `simcore-0.6.0`, HEAD at review `61e728a`.

Official basis re-checked 25 Dec 2026: Microsoft Learn "How network
security groups filter network traffic"
https://learn.microsoft.com/en-us/training/modules/filter-network-traffic-network-security-group-using-azure-portal/4-create-network-security-group
(five-tuple, stateful, default rules, inbound subnet→NIC, outbound
NIC→subnet, intra-subnet). Routing basis: `NETWORK_BEHAVIOR.md`
(Microsoft Learn "Azure virtual network traffic routing", checked
23 Dec 2026): longest-prefix first, identical prefix UDR > BGP > system,
BGP never overrides system/peering VirtualNetwork route.

## Accuracy matrix (executed, not claimed)

| Area | Verdict | Evidence |
|---|---|---|
| Source/destination IP, subnet membership | VERIFIED | NIC IP outside subnet → `ip-outside-subnet` error, simulate = `invalid-configuration`/`INDETERMINATE`; duplicate IP → `ip-conflict` |
| Network relationships | VERIFIED | Peering non-transitive (Phase 5 missing-route test), gateway transit both halves (D5), forwarded-traffic receiving half (D3) |
| Routing | VERIFIED | Probe: /16 system beats /8 UDR (LPM first); identical /16 UDR beats BGP; D7 BGP-vs-VirtualNetwork exception test |
| NSG priority / first match | VERIFIED | Phase 5 priority swap flips result; custom 100–4096, unique per direction (same priority different direction allowed, probe) |
| Inbound order | VERIFIED | Subnet NSG then NIC NSG, both must allow (Phase 5 NIC-deny test) |
| Outbound order | VERIFIED | Probe: NIC deny decides, subnet NSG not evaluated |
| Default rules | VERIFIED | Probes: Internet inbound → `DenyAllInBound`; 168.63.129.16 → `AllowAzureLoadBalancerInBound`; VNet inbound → `AllowVnetInBound` 65000; Internet outbound → `AllowInternetOutBound` 65001 |
| Intra-subnet | VERIFIED | Probe: same-subnet VM→VM denied by subnet NSG inbound rule, deciding rule named |
| Stateful return | VERIFIED (model) | `stateful-return` event; return not re-evaluated |
| Allow/Deny decision + deciding rule | VERIFIED | Structured summary: evaluated routes/rules, deciding rule + priority, limitations on every result |
| Network vs application | VERIFIED | Stopped destination and not-listening port → `destination-unavailable`, `network_decision=NETWORK_ALLOWED`, `application_outcome` separate; stopped + NSG deny → `NETWORK_DENIED` (network evaluated first) |
| Unsupported scenario | VERIFIED | Unknown kind → `UNSUPPORTED_SCENARIO`, never simulated as TCP |

Test evidence 25 Dec 2026: simulation subset
(`test_phase5_simulation`, `test_simcore`, `test_simcore_defects`,
`test_traffic`, `test_asg`, `test_after_mvp`,
`test_phase6_advanced_networking`) **80 passed**. Full suite last
verified Stage 10: pytest 168.

## Gaps / unsupported (honest, probes executed)

1. **Augmented NSG rules MISSING**: one rule with multiple source
   prefixes (`10.0.1.0/24,10.0.2.0/24`) is rejected as invalid; Azure
   allows multiple IPs/ports/tags per rule. Ports already support
   lists/ranges; addresses do not.
2. **Service tags beyond three MISSING**: only `VirtualNetwork`,
   `Internet`, `AzureLoadBalancer` (+ ASG) modelled; e.g. `Storage`
   rule source is rejected, not simulated. Regional tags likewise.
3. **Protocol naming**: Azure "Any" must be entered as `*`; `Any` is
   rejected by validation (cosmetic, but import of real Azure rules
   would need normalisation). Default rule names use `AllowVnet*`
   casing vs official `AllowVNet*` (cosmetic).
4. **Not modelled** (documented in `NETWORK_BEHAVIOR.md`): AVNM
   security admin rules (evaluated before NSGs in Azure), NSG flow
   logs / Network Watcher IP flow verify, service-endpoint routes
   (cannot be overridden by UDR), ExpressRoute-vs-VPN preference and
   ECMP, SNAT/public-IP NAT detail, latency/bandwidth, existing-
   connection persistence across rule changes (each request is a new
   flow; only return traffic of the same request is stateful).
5. Catalog-only resources (46) have no simulated behaviour — labelled,
   never invented.

## Recommendation

Simulation is accurate for its declared scope (network-layer
reachability for modelled resources). Next accuracy increment, in
order: (1) augmented-rule address lists + `Any` normalisation on
import, (2) service-tag registry with modelled prefixes only,
(3) service-endpoint route precedence. None blocks Stage 12.

```
STAGE: 11 Simulation Accuracy Review
STATUS: PASS WITH LIMITATIONS
NEXT: Stage 12 UX & Architecture Review
DECISION REQUIRED: Approve Stage 12?
```
