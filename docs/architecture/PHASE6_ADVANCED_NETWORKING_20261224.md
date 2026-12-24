# Phase 6 — Advanced Networking (24 Dec 2026)

Status: PASS WITH LIMITATIONS. Not deployed (production stays R1
`f32251b`; Phase 2–6 batch on Alex approval).

## Already verified before this phase

Simcore evaluated peering (directional halves, gateway transit,
forwarded traffic, non-transitive hub-spoke), UDR longest-prefix +
precedence, service-tag UDRs, gateway propagation — but only from lab
topologies. The canvas could author VNet/subnet/VM/NSG only.

## Shipped this phase

- **Route Table canvas kind**: palette, node, inspector route editor
  (name/prefix/next-hop type/appliance IP, add/delete), propagate
  gateway routes toggle. Subnet inspector + drag-connect association;
  dashed association edge; subnet badge shows the route table.
- **VNet Peering canvas kind**: palette, node, local/remote VNet
  pickers, plain-language flags (access, forwarded traffic, gateway
  transit = local half, use remote gateways = remote half). Solid
  connectivity edges VNet → peering → VNet; non-transitive warning in
  the inspector; same-VNet pick shows an inline error.
- **Topology contract**: peering nodes serialise as simcore
  `azure.virtualNetworkPeering` connections (never resources);
  route tables as `azure.routeTable` + subnet `route_table_id`.
  Project save/import round-trips both kinds and flags; deleting a
  VNet removes its dangling peering, deleting a route table clears
  subnet associations.
- **Backend validation findings** (never silent): unknown next-hop
  type, VirtualAppliance without next-hop IP, duplicate UDR prefix,
  invalid route CIDR, peering self-loop.
- Exports: Markdown highlights routes/peering flags; Bicep reads the
  simcore `prefix` route shape (routeTables + peering resources were
  already emitted).

## Evidence

- pytest **163 PASS** (157 + 6 new `test_phase6_advanced_networking.py`:
  spoke↔hub delivered, non-transitive → UDR+forwarded fixes →
  forwarded-off denied, access-off blocks, UDR None decisive + removal
  flips, route shape findings, peering self-loop).
- Vitest **73 PASS** (71 + route/peering round-trip + typed edges;
  catalog-copy kind count updated 4 → 6), frontend build PASS.
- Playwright serial exit 0 (tail shows 3 passed; not claimed as full
  count).

## Known limitations

- Peering flags access/forwarded apply to both halves (flat config);
  only gateway transit / use-remote-gateways are directional in the UI.
  Bicep emits one peering direction; the reverse peering resource is
  still a manual add in Azure.
- No VPN gateway / NVA canvas kinds yet (hub-spoke UDR next hop can
  name an appliance IP, but the appliance itself is lab-only).
- Managed Disk is an OS-disk field, not a resource model.
- Full `api/` split of `main.py` still deferred.
- Not pushed/deployed: snapshot push would make production footer
  `f32251b` ≠ GitHub HEAD; batch with next deploy approval.
