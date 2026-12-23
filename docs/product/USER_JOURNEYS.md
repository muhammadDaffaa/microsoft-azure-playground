# User Journeys

Status: PROPOSED (23 Dec 2026). Journeys describe target behaviour; the audit
(`docs/audit/EXISTING_PROJECT_AUDIT.md`) records what exists today.

## J1 — First connectivity (new user, < 5 minutes)

1. Opens the playground; chooses **Networking Lab 1** or a blank project.
2. Blank path: setup hierarchy (MG → Subscription → RG → Region) is offered but
   skippable for a pure networking sandbox; the lab path pre-builds it.
3. Drags a Virtual Network, sets address space `10.0.0.0/16`; drags two Subnets
   inside it (`10.0.1.0/24`, `10.0.2.0/24`) — containment is visual and semantic.
4. Drags two VMs; each auto-creates a NIC (visible, configurable) and is
   assigned the next free private IP in its subnet. IP conflicts are flagged inline.
5. Switches to **Simulate**, picks source VM-A, destination VM-B, protocol ICMP,
   presses Run. Packet animates VM → NIC → subnet → routing → subnet → NIC → VM;
   the bottom timeline lists each event with its decision and reason.
6. Result: **Delivered**, with the effective route and NSG evaluations shown.

Acceptance: no step requires Azure knowledge beyond names; every default is
visible and editable; the same run replays identically.

## J2 — Break it with an NSG, then fix it (troubleshoot loop)

1. From J1, user adds an NSG, associates it to VM-B's subnet, adds inbound rule
   priority 100, Deny, source `10.0.1.0/24`, destination any, port any, protocol any.
2. Re-runs ping: packet stops at destination subnet NSG evaluation. Timeline
   names the rule, priority, five-tuple match, and states that NIC NSG was not
   reached (inbound order: subnet NSG first, then NIC NSG).
3. **Troubleshoot** mode offers "Why did this fail?" → root cause card plus the
   smallest suggested change (raise priority of an allow, narrow the deny, or
   remove association). Suggestions never auto-apply.
4. User edits the rule to Allow (or deletes it; default `AllowVnetInBound`
   65000 then applies) and re-runs: Delivered. Both runs are kept with their
   configuration snapshots so the before/after is comparable.

## J3 — Routing and hub-spoke reasoning (architect)

1. Loads Hub-Spoke template: hub VNet + two spokes, peerings hub↔each spoke.
2. Pings spoke-A VM → spoke-B VM: **No route** — explanation states peering is
   non-transitive and no route via the hub exists.
3. Adds a virtual appliance (or Azure Firewall) in the hub and UDRs in each
   spoke (`10.1.0.0/16 → VirtualAppliance <hub IP>` and mirror), enables
   forwarded traffic on peerings. Re-run: Delivered via appliance, each route
   selection explained by longest-prefix match.
4. Inspects **Effective routes** for a NIC: system, peering, gateway, and UDR
   entries with the winner highlighted for a chosen destination IP.

## J4 — Hybrid connectivity (presales/architect)

1. Adds On-premises network (router + LAN `192.168.10.0/24`), VPN Gateway in
   `GatewaySubnet`, Local Network Gateway, and a Site-to-Site connection.
2. Tunnel state shows Connected/Disconnected as a modelled state (no crypto,
   no telemetry claims). Routes from the LNG address prefixes appear as
   gateway routes in effective routes.
3. Pings on-prem host → Azure VM; timeline crosses the tunnel boundary.
4. Removes the LNG prefix or disconnects the tunnel: **No route** with the
   missing propagation named. Overlapping on-prem/Azure CIDRs are rejected at
   configuration time with the overlap shown.

## J5 — Guided lab with scoring (learner)

1. Picks a lab (objective, initial topology, intentional misconfiguration).
2. Predicts outcome (A/B/C) before running — retained from the current build.
3. Runs diagnostics (ping, effective routes, NSG evaluation) within a hint budget.
4. Fixes the configuration; validator checks objectives against the topology
   and a fresh simulation, not against a stored answer string.
5. Completion report: objectives met, hints used, weak-area tag, replay link.

## J6 — Save, share, export (all users)

1. Project auto-saves locally (anonymous session isolation already exists);
   named save, duplicate, import/export JSON with schema version.
2. Export options, in order of delivery: project JSON → PNG/Markdown summary →
   Bicep skeleton (export only, clearly marked not deployed, no credentials).
3. Import validates schema version and resource types; unknown types import as
   `VISUAL` placeholders with findings, never silently dropped or simulated.

## Journey invariants

- Mode switches (Build / Configure / Simulate / Troubleshoot / Labs) never
  destroy project state; simulation always runs on a frozen snapshot.
- Every failure result names: where it stopped, which rule/route/state caused
  it, and what evidence would change it.
- Keyboard and touch equivalents exist for every drag action; simulation has a
  text twin; `prefers-reduced-motion` disables packet animation, not information.
