# Network Behaviour Model (Azure scope & limitations)

Status: IPAM/routing/NSG/traffic/DNS sections IMPLEMENTED in app/simcore
23 Dec 2026 (tests/test_simcore.py, tests/test_traffic.py); B1 defect fixes
D1-D7 + UDP kind landed as engine `simcore-0.3.0` 23 Dec 2026
(tests/test_simcore_defects.py); application security groups landed as
engine `simcore-0.4.0` 23 Dec 2026 (tests/test_asg.py); failure-inject UI remains PROPOSED. Behaviour basis unchanged. Each behaviour lists its Microsoft Learn basis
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
  **UDR > BGP > system**. Azure exception (D7): a BGP route never overrides
  a system/peering `VirtualNetwork` route, even when more specific; UDRs
  still win by longest-prefix match. No multiple UDRs with the same prefix
  in one table.
  Basis: "Azure virtual network traffic routing" (Microsoft Learn) —
  https://learn.microsoft.com/lb-lu/azure/virtual-network/virtual-networks-udr-overview
  (locale URL as returned by search; canonicalise at implementation).
- Next-hop types modelled: VirtualNetwork, VirtualAppliance (IP; the
  appliance must be in the same or a peered VNet, else `no-route` — D6),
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
  `VirtualNetwork`, `Internet`, `AzureLoadBalancer`. Tags are scoped per
  VNet (D2): `VirtualNetwork` = that VNet's spaces + peered VNets' spaces +
  connected on-premises prefixes (direct VPN or gateway transit); unpeered
  VNets are excluded. `Internet` is the complement, so connected
  on-premises never matches `Internet`. Forwarded traffic through a
  virtual appliance is NSG-evaluated inbound and outbound at the appliance
  subnet/appliance with the original 5-tuple (D4); return traffic is
  stateful and not re-evaluated. Application security groups (ASGs,
  simcore-0.4.0): a rule may name `source_asg_ids`/`destination_asg_ids`
  instead of an address and then matches only packets whose source/
  destination NIC is a member (NIC config `asg_ids`); non-members in the
  same subnet are unaffected by that rule. All member NICs of one ASG
  must be in one VNet, and a rule naming ASGs on both sides requires
  both groups in the same VNet (validation findings, not silent
  mismatch). Basis: Microsoft Learn "Implement application security
  groups" https://learn.microsoft.com/en-us/training/modules/configure-network-security-groups/6-implement-asgs
  (checked 23 Dec 2026).
  Basis: NSG filtering documentation / troubleshooting guide (Microsoft Learn),
  e.g. https://learn.microsoft.com/en-us/troubleshoot/azure/virtual-network/virtual-network-troubleshoot-nsg-blocking-traffic
- Simplification: no flow-log, no Network Watcher IP-flow-verify emulation
  beyond the evaluation trace; security admin rules (AVNM) out of scope.

## VNet peering & hub-spoke
- Peering is **non-transitive**: spokes reach the hub, not each other, without
  direct peering or routed forwarding via an appliance/firewall + UDRs +
  allow-forwarded-traffic. Address spaces must not overlap.
- `allow_forwarded_traffic` is read from the **receiving** VNet's peering
  half (D3); flat config applies to both halves, `config.from`/`config.to`
  override per half.
- Gateway transit IMPLEMENTED (D5): hub half `allow_gateway_transit` +
  spoke half `use_remote_gateways` propagates the hub VPN's on-premises
  prefixes into the spoke as `VirtualNetworkGateway` routes (unless
  route-table gateway propagation is disabled); spoke→hub→tunnel and
  on-prem→hub→spoke traffic is delivered. Model simplification: forwarded-
  traffic flags are not additionally required on the gateway-transit path,
  and a spoke using remote gateways is not blocked from also having its
  own gateway.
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
  UDP probe (`kind=udp`, protocol udp, default port 53) likewise without
  handshake, same listening-port check. HTTP = DNS + TCP + modelled status.
- Internet egress (D1): a forward route to `Internet` for a public external
  destination is `delivered` at the model boundary with no return walk.
  Inbound, an Internet source enters only via a NIC/VM `public_ip` (or
  `public_ip_id` resource address), modelled as NAT to the private IP
  before inbound NSG evaluation; no public IP = `no-route`. Limitation:
  VM→VM traffic addressed to the peer's public IP across unpeered VNets is
  evaluated on the private path, not as an Internet hairpin.
- Traceroute = hop subsequence of the same event stream (modelled hops, not
  ICMP TTL probing of real devices; labelled as such).
- Timeout vs denied vs no-route mapping documented per case in tests;
  silent-drop cases produce `timeout` only where the model explicitly says so.

## Failure model
- Node down, AZ down (existing), tunnel down, appliance forwarding off.
  Failures are injects on a snapshot; outcomes recompute deterministically.
  No partial-failure probability, no latency/bandwidth simulation in MVP.
