# Network Behaviour Model (Azure scope & limitations)

Status: IPAM/routing/NSG/traffic/DNS sections IMPLEMENTED in app/simcore
23 Dec 2026 (tests/test_simcore.py, tests/test_traffic.py); B1 defect fixes
D1-D7 + UDP kind landed as engine `simcore-0.3.0` 23 Dec 2026
(tests/test_simcore_defects.py); application security groups landed as
engine `simcore-0.4.0` 23 Dec 2026 (tests/test_asg.py); after-MVP slices
landed as engine `simcore-0.5.0` 23 Dec 2026 (tests/test_after_mvp.py):
Azure Firewall network rules, Private Endpoint + privatelink DNS depth,
Application Gateway / Load Balancer backend health, service-tag UDRs,
dual-stack IPv6; service tags landed as engine `simcore-0.7.0` and
VPN/NVA canvas validation + LNG test-host hybrid endpoint as engine
`simcore-0.8.0` 27 Dec 2026 (tests/test_vpn_nva_peering.py); Phase 1
simulation accuracy as engine `simcore-0.9.0` 28 Dec 2026
(tests/test_phase1_simulation_accuracy.py): protocol Any
normalisation completed (Azure Firewall ARM protocols array),
service-endpoint routes, arm_type registry for MVP Azure types.
Failure-inject UI remains PROPOSED. Behaviour basis unchanged. Each behaviour lists its Microsoft Learn basis
(checked 23 Dec 2026) and the model's deliberate simplifications. Behaviour
not listed here is not simulated. Citations are to official Microsoft
documentation; page content must be re-verified at implementation time and
the checked date updated in the registry.

## IP addressing
- CIDR validation, subnet-in-VNet, sibling-subnet overlap,
  VNet↔VNet and VNet↔on-prem overlap detection, NIC IP allocation/conflicts.
- Azure-reserved addresses in each IPv4 subnet (first four + last) are excluded
  from auto-allocation and flagged if manually chosen.
  Basis: Azure Virtual Network / subnet documentation (verify exact reserved
  set at implementation).
- IPv6 dual-stack (simcore-0.5.0): VNet `address_spaces` may include IPv6,
  subnet `prefix_v6` must be exactly /64 and inside a VNet IPv6 space, NIC
  `private_ip_v6` sits alongside the required IPv4 `private_ip` (IPv6-only
  NICs are not supported). Traffic selects IPv6 via request `ip_version=6`,
  an IPv6 destination, or an AAAA answer. System routes mirror IPv4 (VNet
  spaces → VirtualNetwork, `::/0` → Internet); NSG rules may use IPv6
  prefixes and the VirtualNetwork/Internet tags are family-aware. No IPv6
  reserved-address set is modelled/claimed; IPv6 UDRs, peering spaces, and
  service-tag prefixes work through the same route selection. Not modelled:
  IPv6 public-IP NAT detail, NAT64 (Azure does not translate), DHCPv6/SLAAC.
  Basis: Microsoft Learn "Overview of IPv6 for Azure Virtual Network"
  (checked 23 Dec 2026)
  https://learn.microsoft.com/vi-vn/azure/virtual-network/ip-services/ipv6-overview
  (locale URL as returned by search).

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
  VirtualNetworkGateway, Internet, None,
  VirtualNetworkServiceEndpoint (service endpoints, below). ECMP
  preview behaviour: out of scope.
- Service-tag UDRs (simcore-0.5.0): a route prefix (or `service_tag`) may
  name a service tag such as `AzureCloud`. Real tag prefixes are
  Microsoft-managed and change, so the model expands a tag only to
  prefixes modelled in topology/route-table config
  `service_tag_prefixes`; with none modelled the route is shown in
  effective routes, matches nothing, and selection says so — prefixes are
  never invented. `VirtualNetwork`, `Internet`, `AzureLoadBalancer`, and
  `AzurePlatformDNS/IMDS/LKM` are unsupported in UDRs (validation finding,
  not a route); at most 25 service-tag routes per route table.
  Basis: Microsoft Learn "Azure service tags overview" + "Azure virtual
  network traffic routing" (checked 23 Dec 2026)
  https://learn.microsoft.com/en-us/azure/virtual-network/service-tags-overview
- Service-endpoint routes (simcore-0.9.0): subnet config
  `service_endpoints[]` entries are `"Microsoft.Storage"` strings or
  `{"service": ..., "prefixes": [...]}` dicts for the GA services on
  Microsoft Learn "Azure virtual network service endpoints"
  (Microsoft.Storage/.Global, Microsoft.Sql, Microsoft.AzureCosmosDB,
  Microsoft.KeyVault, Microsoft.ServiceBus, Microsoft.EventHub,
  Microsoft.Web, Microsoft.CognitiveServices,
  Microsoft.ContainerRegistry; checked 28 Dec 2026
  https://learn.microsoft.com/en-us/AZURE/virtual-network/virtual-network-service-endpoints-overview).
  Enabling an endpoint adds `VirtualNetworkServiceEndpoint` routes
  only on that subnet; they are preferred over more specific BGP
  routes and cannot be overridden by a UDR/route table (Microsoft
  Learn "Azure virtual network traffic routing", checked 28 Dec
  2026). Service prefixes are Microsoft-managed public IPs and are
  never invented: an endpoint expands only to modelled prefixes
  (entry `prefixes`, or topology `service_tag_prefixes` under the
  mapped tag Storage/Sql/AzureKeyVault); with none modelled it is a
  placeholder that matches nothing and route selection names it
  (INDETERMINATE). Unknown/duplicate endpoints are validation
  findings. Traffic via a modelled endpoint egresses to the service
  at the model boundary. Not modelled: service-side VNet rules/
  firewall, source-IP switch, standard service endpoints/network
  identifiers, per-region Sql restriction. No canvas editor yet —
  endpoints round-trip through topology import/export only.
- Effective routes are computed per NIC/subnet and explainable per destination.

## NSG policy
- Five-tuple match (source, source port, destination, destination port,
  protocol); custom priority 100–4096, unique per direction; first match wins.
  Protocol `Any` (any case) normalises to `*` in NSG rules, Azure
  Firewall network rules (incl. the ARM `protocols: ["Any"]` array
  form), snapshot import, and Bicep/Terraform/Markdown export
  (Microsoft Learn NSG rule protocol TCP/UDP/ICMP/Any, checked
  28 Dec 2026). ESP/AH are not modelled packet protocols.
- Default rules always present, shown read-only: inbound AllowVnetInBound
  65000, AllowAzureLoadBalancerInBound 65001, DenyAllInBound 65500; outbound
  AllowVnetOutBound 65000, AllowInternetOutBound 65001, DenyAllOutBound 65500.
- Order: inbound subnet NSG → NIC NSG; outbound NIC NSG → subnet NSG; both
  must allow. Stateful return traffic for an allowed flow is permitted.
- Source/destination forms: IP, CIDR, `*`, augmented comma lists, and
  service tags from the M3 registry (`app/simcore/service_tags.py`):
  `VirtualNetwork`, `Internet`, `AzureLoadBalancer` match exactly;
  `AzureCloud`, `Storage`, `Sql`, `AzureKeyVault`, `AzureMonitor`,
  `AzureTrafficManager`, `ApiManagement`, `AzureResourceManager`,
  `AzureActiveDirectory` (the Microsoft Entra ID tag) match only
  prefixes modelled in topology config `service_tag_prefixes`, incl.
  regional forms (`Storage.WestUS`) where Microsoft Learn allows
  regional scope (AzureCloud/Storage/Sql/AzureKeyVault/ApiManagement).
  A modelled base key decides match and non-match; modelled regional
  keys are partial (inside matches, outside stays indeterminate for
  the base tag; a regional tag resolves only via its exact key);
  `AzureCloud` also matches any modelled service-tag prefix and never
  matches private space. With nothing modelled, a rule that could be
  the first match with access differing from the first definitive
  match makes the decision explicitly **INDETERMINATE** (outcome
  `indeterminate`, network decision `INDETERMINATE`, limitation named
  in the result) — prefixes are never invented and the flow is never
  silently allowed/denied. Unknown tag names are validation findings
  listing the known registry. Basis: Microsoft Learn "Azure service
  tags overview" (checked 27 Dec 2026)
  https://learn.microsoft.com/en-us/azure/virtual-network/service-tags-overview
  Tags are scoped per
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
  traffic flags are not additionally required on the gateway-transit path.
  Gateway-transit conflicts are validated plainly (simcore-0.8.0):
  use-remote-gateways on a VNet with its own gateway, more than one
  remote-gateway peering per VNet, or both transit flags on one half
  are errors; incomplete transit (peer does not allow transit) and
  allow-transit without a gateway are warnings. Canvas peering flags
  are directional per half; legacy flat flags migrate on load, and
  Bicep/Terraform export both peering directions.
  Basis: hub-and-spoke design guide + gateway-transit documentation
  (Microsoft Learn), e.g. https://learn.microsoft.com/en-us/azure/networking/design-guide/hub-spoke?pivots=lift-shift

## Hybrid VPN
- Model: VPN Gateway in `GatewaySubnet`, Local Network Gateway (public IP/FQDN
  + address prefixes), connection with modelled tunnel state
  (Connected/Disconnected). Static prefixes propagate as gateway routes;
  BGP toggle models route advertisement/withdrawal effects, not the BGP
  protocol. No IPsec/IKE cryptography, no SA/DPD telemetry, no throughput model.
  Canvas (M3, simcore-0.8.0): VPN gateway SKU, LNG prefixes + modelled
  on-premises test host (`test_host_ip`, must sit inside a prefix; the
  hybrid ping endpoint), connection tunnel state/BGP, NVA private IP +
  forwarding flag (off = routed traffic drops at the appliance).
  GatewaySubnet naming/size/NSG and empty LNG prefixes are plain
  warnings in the validation summary (Microsoft Learn VPN Gateway
  settings, checked 27 Dec 2026: name exactly `GatewaySubnet`, /27 or
  larger recommended, NSGs unsupported there); warnings never block a
  simulation — tunnel/forwarding state drives traffic. Invalid SKU,
  tunnel state, LNG prefix CIDRs, test host outside prefixes, and
  NVA IP problems are errors.
  Basis: VPN Gateway S2S/BGP documentation (Microsoft Learn), e.g.
  https://learn.microsoft.com/en-us/azure/architecture/reference-architectures/hybrid-networking/hybrid-vpn-connectivity

## DNS
- Azure-provided DNS vs custom server list on VNet; private DNS zone linked
  to VNets with modelled A records; resolution trace shows server, zone
  link, answer or failure. Zone `zone_name` enables short record names.
- Private Endpoint depth (simcore-0.5.0): `azure.privateEndpoint` is a NIC
  in a subnet (`private_ip`, `fqdn`, modelled `public_ip`, optional
  `target_id`, `public_network_access`). The service FQDN CNAMEs to a
  privatelink name (insert `privatelink.` after the first label, or config
  `privatelink_fqdn` for services whose suffix differs, e.g. Key Vault).
  A `privatelink.*` private DNS zone linked to the source VNet answers
  with the A record (or the endpoint IP when a modelled DNS zone group is
  configured) → traffic goes to the private IP. Linked zone without a
  record fails resolution instead of falling back. No linked zone → the
  modelled public IP answers and the endpoint is bypassed; if
  `public_network_access=disabled` the service then rejects the
  connection (denied, modelled HTTP 403) because DNS and access control
  are independent. Subnet NSG policy on the private-endpoint subnet is
  not modelled. Basis: Microsoft Learn "Azure Private Endpoint private
  DNS zone values" (checked 23 Dec 2026)
  https://learn.microsoft.com/en-ie/azure/private-link/private-endpoint-dns
  (locale URL as returned by search).
- Simplification: no public DNS recursion, TTL effects, or conditional
  forwarding in MVP.

## Azure Firewall (simcore-0.5.0)
- `azure.azureFirewall` in a subnet with `private_ip` and
  `network_rules[]` (name, priority 100–65000, Allow/Deny, protocol
  tcp/udp/icmp/any, source/destination addresses as IP/CIDR/`*`/service
  tag, destination ports). Reached as a VirtualAppliance UDR next hop.
  Rules are terminating, evaluated lowest priority first, first match
  decides; no match = default deny. The event trace lists every rule
  evaluated and which fields failed. Return traffic is stateful and not
  re-evaluated (model). Service-tag addresses use the same M3 registry
  and modelled `service_tag_prefixes` as NSGs (never invented ranges);
  an unmodelled-tag rule that could match first with a different
  action makes the firewall decision explicitly INDETERMINATE instead
  of a silent default deny.
- Not modelled: DNAT rules, application/FQDN rules, rule collection
  groups / Firewall Policy inheritance, threat-intelligence filtering,
  IDPS/TLS inspection, SNAT, the built-in infrastructure rule collection,
  and `AzureFirewallSubnet` naming enforcement.
  Basis: Microsoft Learn "Azure Firewall rule processing logic"
  (checked 23 Dec 2026) https://learn.microsoft.com/azure/firewall/rule-processing

## Application Gateway / Load Balancer (simcore-0.5.0)
- `azure.applicationGateway` / `azure.loadBalancer` with frontend IP/port,
  `backend_port`, `probe{protocol,port,path}`, and `backend_pool[]`
  (resource ids). Each backend is probed deterministically from modelled
  state: explicit `health`/`probe_healthy` override, stopped/responds=
  false, listening ports vs probe port, HTTP status 200–399 for HTTP
  probes, and inbound NSG vs the probe source (Load Balancer probes come
  from 168.63.129.16 / `AzureLoadBalancer`; Application Gateway probes
  from the modelled private frontend IP). Unhealthy backends are excluded
  from new requests, with a per-backend health-probe event.
- No healthy backend: Application Gateway returns **502** (outcome
  `destination-unavailable`, `http_status=502`); Load Balancer is L4 and
  returns no HTTP status — no new flows are sent, modelled as `timeout`.
  Selection: Load Balancer hashes the flow 5-tuple over healthy backends;
  Application Gateway takes the first healthy backend (round-robin state
  not modelled). Packet source is preserved through the frontend (SNAT
  not modelled); return via the frontend is stateful (model).
- Not modelled: probe interval/threshold timing, path-based routing,
  cookie affinity, WAF, TLS termination, established-flow preservation.
  Basis: Microsoft Learn Application Gateway health monitoring +
  troubleshooting 502, Load Balancer components/health probes
  (checked 23 Dec 2026)
  https://learn.microsoft.com/en-us/azure/application-gateway/application-gateway-troubleshooting-502
  https://learn.microsoft.com/en-us/azure/load-balancer/components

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
