# Feature Specification

Status: PROPOSED (23 Dec 2026). Scope key: **MVP** = first networking release,
**Next** = following increment, **Later** = direction only. Existing features
are marked **Keep** with their audit reference.

## Operating modes

### Build mode
- Searchable, categorised resource catalog; drag-and-drop placement. **Keep + extend**
  (palette exists; needs subnet/NIC/NSG/route-table/peering types).
- Nested containers: Region ⊃ VNet ⊃ Subnet ⊃ NIC/VM; on-prem site ⊃ LAN.
  Containment is semantic (parent references), not just drawing. **MVP**
- Typed ports/handles per resource; connection validation with reasons
  (e.g. NSG associates to subnet/NIC only; peering needs two VNets). **MVP**
- Zoom, pan, minimap, multi-select, grouping. **MVP** (absent today)
- Undo/redo (full command history), copy/paste/duplicate. **MVP**
  (today: detach-undo only, duplicate node only)
- Save/load/import/export JSON with schema version. **Keep + version**
- Optional auto-layout; manual positions always preserved. **Next**
- Landing Zone hierarchy setup (MG → Subscription → RG → Region). **Keep**

### Configure mode
- Inspector per resource driven by its configuration schema: typed fields,
  defaults, validation, contextual help with Microsoft Learn reference. **Keep + extend**
- MVP schemas: VM (OS, size, power state, NIC, private/public IP), VNet
  (address spaces, DNS), Subnet (prefix, NSG/route-table association),
  NIC (IP configuration, NSG association), NSG (rule table editor: priority,
  direction, protocol, source/destination, ports, allow/deny; default rules
  shown read-only), Route Table (routes: prefix, next-hop type/IP;
  propagate-gateway-routes toggle), VNet Peering (allow virtual network access,
  forwarded traffic, gateway transit / use remote gateways), VPN Gateway +
  Local Network Gateway + connection (tunnel state, prefixes, BGP on/off as
  route-advertisement model), On-prem Router/LAN. **MVP**
- Validation findings inline and in a findings list; invalid configuration
  blocks simulation with named errors, never silent correction. **MVP**

### Simulation mode
- Controls: Run, Pause, Resume, Stop, Reset, Step, speed, packet animation,
  event timeline, packet inspector (five-tuple, current hop, last decision). **MVP**
  (today: run + step scrubber over a tier-flow log; no pause/speed/packet model)
- Requests: ICMP ping, TCP connect (port), UDP probe, DNS lookup, HTTP request
  (composed of DNS + TCP + modelled response). **MVP: ICMP/TCP/DNS; Next: HTTP**
- Deterministic discrete-event core, independent of rendering; snapshot +
  request stored per run; replay identical. **MVP**
- Outcomes: Delivered, Denied (rule named), No route, DNS failure, Invalid
  configuration, Destination unavailable, Timeout (modelled, e.g. silent drop
  vs explicit deny distinction documented per case). **MVP**

### Troubleshoot mode
- Ping, traceroute (hop list from the same event model), DNS lookup, TCP test,
  effective routes per NIC, NSG evaluation trace (subnet + NIC, both
  directions), firewall rule evaluation when a firewall is in path,
  connectivity diagnosis with root-cause card. **MVP** (firewall eval: **Next**)
- Each diagnostic reuses the simulation core; no separate logic path that can drift.

### Learning Lab mode
- Guided labs (objective, initial state, intentional mistakes, hints,
  validation, scoring, completion report) and free-form sandbox. **Keep + extend**
  (today: 5 predict→reveal labs; needs fix-it validation and scoring)
- MVP labs map 1:1 to the seven MVP scenarios in
  `docs/engineering/MVP_BACKLOG.md`.

## Retained existing capabilities (do not regress)

Architecture what-if flow/attack/AZ-down simulation, per-resource config for
47 playable services, Landing Zone setup/visual, world regions + availability
model, Retail Prices cost ESTIMATE, MCP read/simulate surface, anonymous
session isolation, scenario predict→reveal→debrief. These sit beside the new
networking core; the tier-flow engine remains for architecture labs and is not
relabelled as network simulation.

## Catalog direction

Full target catalog (network, compute, storage/database, identity/security,
hybrid) is specified in `docs/architecture/RESOURCE_SCHEMA.md`. Breadth is
added only with honest capability status: a catalog row may be `VISUAL` for a
long time; it becomes `SIMULATABLE` only with tested behaviour. The current
93-row catalog (47 playable, 46 catalog-only) is the starting point, not a
promise of 200+ rows.
