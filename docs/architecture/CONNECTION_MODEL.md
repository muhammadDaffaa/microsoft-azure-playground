# Connection Model

Status: PROPOSED (23 Dec 2026). Core correction over the current build, where
edges are stored but ignored by simulation.

## Four distinct relationship kinds

| Kind | Meaning | Examples | Affects simulation? |
|---|---|---|---|
| Containment | Parent/child structure | VNet ⊃ Subnet ⊃ NIC; RG ⊃ resource; site ⊃ LAN | Yes — addressing, scope, inheritance |
| Association | Configuration attachment | NSG → subnet/NIC; route table → subnet; public IP → NIC | Yes — policy/routing inputs |
| Connectivity | A modelled network path exists | Peering VNet↔VNet; VPN connection gateway↔LNG; NIC in subnet | Yes — route propagation |
| Visual link | User-drawn annotation/dependency | "app depends on SQL" | **No** — labelled non-semantic in UI |

A line on the canvas always declares its kind. Nothing connects silently:
auto-suggested links are previewed and confirmed, and their kind is shown.
Deleting a connection deletes its semantics (e.g. removing a peering removes
its routes) and the next simulation reflects that.

## Connection record

```jsonc
{
  "id": "conn-7",
  "kind": "connectivity",               // containment | association | connectivity | visual
  "type": "azure.virtualNetworkPeering",// typed by registry port pair
  "from": { "resource": "vnet-hub", "port": "peering" },
  "to":   { "resource": "vnet-spoke-a", "port": "peering" },
  "config": { "allow_virtual_network_access": true,
              "allow_forwarded_traffic": false,
              "allow_gateway_transit": false,
              "use_remote_gateways": false },
  "state": "connected"                  // derived: connected | disconnected | invalid
}
```

Peering is modelled as one connection with two directional config halves
(hub→spoke and spoke→hub flags), matching Azure's directional peering
properties; the UI edits both sides explicitly so asymmetric mistakes are
teachable. VPN connection similarly carries tunnel state as modelled state.

## Validation at connect time (with reasons, not silent refusal)

- Port type compatibility (registry-declared accepts lists).
- Cardinality: one NSG per subnet/NIC association slot; one route table per
  subnet; one VPN gateway per VNet; NIC belongs to exactly one subnet.
- Addressing: peering/VPN between overlapping address spaces is invalid and
  the overlap is shown; subnet prefix must sit inside a VNet address space
  and not overlap sibling subnets.
- Special subnets: `GatewaySubnet` (and later `AzureFirewallSubnet`,
  `AzureBastionSubnet`) name/size rules enforced when the dependent resource
  is placed.
- Cycles in containment are impossible by construction; visual links may cycle.

## From today's edges

Imported legacy projects: nodes → resource instances; edges → `visual` links
with a findings note "legacy link — no network semantics; re-wire as peering/
association to simulate". No silent reinterpretation of user drawings as
connectivity.
