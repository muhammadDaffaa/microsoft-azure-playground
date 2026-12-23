# Network Behaviour Model (Azure scope & limitations)

Status: IPAM/routing/NSG/traffic/DNS sections IMPLEMENTED in app/simcore
23 Dec 2026 (tests/test_simcore.py, tests/test_traffic.py); failure-inject
UI remains PROPOSED. Behaviour basis unchanged. Each behaviour lists its Microsoft Learn basis
(checked 23 Dec 2026) and the model's deliberate simplifications. Behaviour
not listed here is not simulated. Citations are to official Microsoft
documentation; page content must be re-verified at implementation time and
the checked date updated in the registry.

## IP addressing
- IPv4 only in MVP. CIDR validation, subnet-in-VNet, sibling-subnet overlap,
  VNet↔VNet and VNet↔on-prem overlap detection, NIC IP allocation/conflicts.
- Azure-reserved addresses in each subnet (first four + last) are excluded
  from auto-allocation and flagged if manually chosen.
  Basis: Azure Virtual Network / subnet documentation (verify exact reserved
  set at implementation).

## Routing
- System routes per subnet (VNet-local, `0.0.0.0/0` → Internet, RFC1918/CGNAT
  → None unless overridden/propagated), peering routes, gateway routes from
  LNG prefixes/BGP advertisements, UDR override.
- Selection: longest-prefix match first; identical prefix precedence
  **UDR > BGP > system**. No multiple UDRs with the same prefix in one table.
  Basis: "Azure virtual network traffic routing" (Microsoft Learn) —
  https://learn.microsoft.com/lb-lu/azure/virtual-network/virtual-networks-udr-overview
  (locale URL as returned by search; canonicalise at implementation).
- Next-hop types modelled: VirtualNetwork, VirtualAppliance (IP),
  VirtualNetworkGateway, Internet, None. Service-tag UDR prefixes and ECMP
  preview behaviour: out of MVP scope, labelled `MISSING` if entered.
- Effective routes are computed per NIC/subnet and explainable per destination.

## NSG policy
- Five-tuple match (source, source port, destination, destination port,
  protocol); custom priority 100–4096, unique per direction; first match wins.
- Default rules always present, shown read-only: inbound AllowVnetInBound
  65000, AllowAzureLoadBalancerInBound 65001, DenyAllInBound 65500; outbound
  AllowVnetOutBound 65000, AllowInternetOutBound 65001, DenyAllOutBound 65500.
- Order: inbound subnet NSG → NIC NSG; outbound NIC NSG → subnet NSG; both
  must allow. Stateful return traffic for an allowed flow is permitted.
- Source/destination forms in MVP: IP, CIDR, `*`, and service tags
  `VirtualNetwork`, `Internet`, `AzureLoadBalancer` (evaluated against the
  topology). Application Security Groups: next increment.
  Basis: NSG filtering documentation / troubleshooting guide (Microsoft Learn),
  e.g. https://learn.microsoft.com/en-us/troubleshoot/azure/virtual-network/virtual-network-troubleshoot-nsg-blocking-traffic
- Simplification: no flow-log, no Network Watcher IP-flow-verify emulation
  beyond the evaluation trace; security admin rules (AVNM) out of scope.

## VNet peering & hub-spoke
- Peering is **non-transitive**: spokes reach the hub, not each other, without
  direct peering or routed forwarding via an appliance/firewall + UDRs +
  allow-forwarded-traffic. Address spaces must not overlap.
- Gateway transit: hub `allowGatewayTransit` + spoke `useRemoteGateways`
  (+ forwarded traffic both ways); spoke with remote gateway cannot have its
  own VPN/ExpressRoute gateway; gateway routes propagate unless route-table
  propagation is disabled.
  Basis: hub-and-spoke design guide + gateway-transit documentation
  (Microsoft Learn), e.g. https://learn.microsoft.com/en-us/azure/networking/design-guide/hub-spoke?pivots=lift-shift

## Hybrid VPN
- Model: VPN Gateway in `GatewaySubnet`, Local Network Gateway (public IP/FQDN
  + address prefixes), connection with modelled tunnel state
  (Connected/Disconnected). Static prefixes propagate as gateway routes;
  BGP toggle models route advertisement/withdrawal effects, not the BGP
  protocol. No IPsec/IKE cryptography, no SA/DPD telemetry, no throughput model.
  Basis: VPN Gateway S2S/BGP documentation (Microsoft Learn), e.g.
  https://learn.microsoft.com/en-us/azure/architecture/reference-architectures/hybrid-networking/hybrid-vpn-connectivity

## DNS
- Azure-provided DNS vs custom server list on VNet; private DNS zone linked
  to VNets with modelled A records (incl. Private Endpoint pattern from the
  existing lab); resolution trace shows server, zone link, answer or failure.
- Simplification: no public DNS recursion, TTL effects, or conditional
  forwarding in MVP.

## Traffic & diagnostics
- ICMP echo request/reply as a flow with NSG/routing evaluation both ways
  (stateful return). TCP connect = SYN path evaluation + modelled accept/
  refuse by destination port state (listening ports configurable on VM/host).
  UDP probe likewise without handshake. HTTP = DNS + TCP + modelled status.
- Traceroute = hop subsequence of the same event stream (modelled hops, not
  ICMP TTL probing of real devices; labelled as such).
- Timeout vs denied vs no-route mapping documented per case in tests;
  silent-drop cases produce `timeout` only where the model explicitly says so.

## Failure model
- Node down, AZ down (existing), tunnel down, appliance forwarding off.
  Failures are injects on a snapshot; outcomes recompute deterministically.
  No partial-failure probability, no latency/bandwidth simulation in MVP.
