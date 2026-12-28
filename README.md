# Azure Playground

Interactive Azure architecture lab: design on a canvas, configure real-world
settings per resource, then simulate traffic flow, attacks, and failures —
deterministically, with no Azure subscription and no credentials.

**Status (23 Dec 2026): active development** — Phase 0 (truth/foundations) +
simcore slice (IPAM/routing/NSG) approved by the owner; design docs in
`docs/`. Live instance: https://azureplayground.eastasia.cloudapp.azure.com/
(public Azure VM, anonymous session-cookie isolation, optional account).

**UI cutover (23 Dec 2026, owner decision):** the classic UI
(`app/static/index.html`, formerly `/classic`) is removed entirely.
`/` serves the workspace bundle only (no classic fallback); legacy page
URLs `/classic` and `/workspace` (with or without trailing slash)
redirect to `/`, while `/workspace/assets/*` stays mounted for the root
bundle. Official Azure icons stay at `app/static/icons/` (+ `NOTICE.txt`),
served under `/static/icons/` for the workspace frontend.

## Deployment truth (Phase 0, 23 Dec 2026)

- **Public**: Azure VM at https://azureplayground.eastasia.cloudapp.azure.com/
  with `PUBLIC_SESSIONS=1` — login optional; each visitor gets an anonymous
  session cookie and projects/designs/runs are scoped to that session
  (owner stored as SHA-256 of the token). An optional handle+passphrase
  account (scrypt hash, server-side session cookie) claims that workspace
  for cross-device access. No email is collected: registration issues 8
  single-use recovery codes (shown once, stored only as SHA-256 hashes);
  a code resets a forgotten passphrase and revokes all account sessions.
  Logged-in users can replace the set (current passphrase required),
  which is also how pre-recovery accounts get codes. Losing both the
  passphrase and every code means the account cannot be recovered. Saved projects can be shared with revocable,
  expiring read-only links. Template: `docker-compose.public.yml`.
- **Connected read-only snapshot import**: upload an exported Azure JSON
  snapshot (`az resource list`, Resource Graph, or ARM template shape).
  VNet/subnet/NSG/NIC resources map to the canvas; unsupported resources
  and missing fields are reported, never guessed. No Azure credentials are
  received, no ARM calls are made, and Azure is never mutated. A live
  OAuth/ARM connected mode is not implemented.
- **Private**: Raspberry Pi profile in `docker-compose.yml` (LAN/Tailscale
  binds, shared workspace, flag off).
- **MCP exposure decision**: `/mcp` is **private by default**. The default
  Host/Origin allowlist covers Pi LAN/Tailscale/localhost only, so the public
  host is rejected unless `MCP_ALLOWED_HOSTS`/`MCP_ALLOWED_ORIGINS` are set
  deliberately (wildcards refused). MCP tools stay read/simulate-only.
- **Production source recovered (B0, 23 Dec 2026)**: production source
  tree (153 files, data disk `/mnt/azure-playground/app`) is SHA-256
  identical to repo HEAD `f82edcc`; catalog 93 / playable 47 both sides.
  `/openapi.json` 404 in production is intentional Caddy edge policy
  (`/docs`, `/redoc`, `/openapi.json` blocked), not a build difference.
  Evidence: `docs/audit/B0_PRODUCTION_SOURCE_RECOVERY_20261223.md`.
  This repo is the production source of truth; later deploys (B1–B3,
  parity, labs, cutover) shipped from it the same day.
- **Public guards**: request bodies > 512 KiB -> 413 (`MAX_BODY_BYTES`);
  rate limits per IP+session, sliding 60 s: writes 300/min
  (`RATE_LIMIT_WRITE_PER_MIN`), simulate/cost/scenario-run 120/min
  (`RATE_LIMIT_SIMULATE_PER_MIN`) -> 429. In-memory per process (single
  container); multi-replica needs edge limiting.
- **Dependencies**: `requirements.lock` pins exact versions (regenerate
  instructions in its header); Docker image runs non-root with a healthcheck.
- **Project schema**: documents carry `schema_version` (current 3).
  Schema v3 stores the nested simcore topology (`resources[]` +
  `connections[]` + layout, parent_id preserved); legacy v1/v2 projects
  still load as v2, edges becoming typed `visual` connections with a
  finding — explicitly non-semantic, never reinterpreted as network
  connectivity.
- **Registry + simcore**: `GET /api/registry` lists resource types with
  capability status (VISUAL/CONFIGURABLE/CONNECTABLE/SIMULATABLE/DEPLOYABLE)
  at honest status; `app/simcore/` is the pure IPAM/routing/NSG core
  (no web imports), covered by `tests/test_simcore.py`. The registry is
  also the single source for frontend palette copy (purpose/analogy),
  inspector config fields/defaults and the pricing baseline mapping:
  `scripts/generate_frontend_registry.py` generates the checked-in
  `frontend/src/registry.generated.ts`, and
  `tests/test_registry_frontend_drift.py` fails if the registry changes
  without regenerating (remaining drift is listed in
  `docs/architecture/REGISTRY_FRONTEND_GENERATION_20261227.md`).

## How the system works

```
Browser (React workspace bundle, frontend/)
   |  same-origin /api/* only
FastAPI backend (Docker) ---- SQLite (projects, designs, runs, price cache)
   |-- catalog.json      125 services, 47 playable (networking scope first)
   |-- engine.py         pure deterministic simulation: state -> event log
   |-- scenarios/*.json  what-if labs as data (predict -> reveal -> debrief)
   |-- regions.py        60-region snapshot + availability model
   |-- resource_config.py per-resource config schemas (47/47 playable)
   |-- registry.py        resource type registry (capabilities/ports, honest status)
   |-- simcore/           pure network core: IPAM + routing + NSG (headless)
   |-- labs.py            MVP networking labs + simcore validator
   |-- pricing.py        Azure Retail Prices baseline ESTIMATE, 24h cache
   `-- mcp_api.py        MCP Streamable HTTP, read/simulate-only tools
```

1. **Setup first** — Management Group -> Subscription -> Resource Group ->
   Region, before placing resources (Landing Zone style).
2. **Build** — drag Azure icons from the palette into AZ columns, connect
   wires with the Link tool, rename resources, move them between resource
   groups, configure each resource (SKU, public access, WAF mode, CIDRs...).
3. **Simulate** — Flow / Attack / AZ-down run through the pure engine; the
   animation is a view over the event log, and the same log renders as a
   numbered text twin. Control toggles and per-resource config flip outcomes.
4. **Learn** — 5 labs (AZ 2 down, SQLi vs Web Firewall, Private Endpoint DNS,
   Landing Zone, multi-region): predict A/B/C, reveal, quiz, teach-back.
5. **Cost** — baseline ESTIMATE per design from the public Retail Prices API;
   usage-metered services stay MISSING, never guessed.
6. **Save** — user projects (nodes, edges, config, hierarchy, regions) in
   SQLite; duplicate / export / import JSON.

**Runtime is 0-token**: no LLM, no API keys. The only outbound call is the
public, unauthenticated Azure Retail Prices API for cost estimates (cached).
Catalog facts (AZ model, scope, region data) are docs-validated snapshots
with source + checked date; anything unverified is labelled MISSING.
Catalog-only services (46) are searchable but cannot simulate — behaviour
is never invented. This is an educational model, not a deployment template,
and scores/estimates are Playground rubrics, not official Microsoft output.

## Run it

```bash
docker compose up -d --build   # binds LAN/Tailscale IPs in docker-compose.yml — edit for your host
python -m pytest tests/ -q     # test suite
```

API docs at `/docs`, MCP at `/mcp`, health at `/health`.
Diagnostics (simcore): `POST /api/diagnostics/ping|traceroute|tcp|http|dns|effective-routes|nsg-trace`
with a topology dict; invalid topology returns 422 findings. Every
successful diagnostics result (and every MVP lab validation) persists
as a session-scoped simulation run (latest 100/session) and the
response gains `run_id`: `GET /api/simulation-runs?limit=` summaries,
`GET /api/simulation-runs/{id}` detail incl. topology/request/result,
`POST /api/simulation-runs/{id}/replay` deterministic re-execution
persisted as a new run with `replay_of` + `matches_original`.
MVP labs (Milestone 3, backend API; `app/labs.py`): `GET /api/mvp-labs`,
`GET /api/mvp-labs/{id}` (objective/tasks/hints/initial topology/
request/checks), `POST /api/mvp-labs/{id}/validate {topology, answers?}`
scored validator over a fresh simcore simulation — eight labs:
basic-vnet, nsg-blocking, nsg-troubleshooting, route-table-udr,
cidr-overlap, hub-spoke, hybrid-vpn, application-security-groups
(ASG membership in simcore-0.4.0). Product name is
exactly **Azure Playground** (title/OG/Twitter metadata; independent lab, not
Microsoft).

## ① Landing Zone setup first + AWAF (22 Dec 2026)
Header **① Setup** (auto-opens on **＋ New** project; resources cannot be added
until confirmed): step 1 Management Group -> 2 Subscription (filtered by MG)
-> 3 Resource Group (filtered by subscription) -> 4 Region (60-region select;
sets the RG region + canvas Region A) -> 5 **Azure WAF (AWAF)** mode
Prevention / Detection / Off. Each level has **＋ New** (created under the
selected parent); **＋ ALZ template** populates the CAF Platform / Landing
Zones / Corp / Online / Sandbox structure first. Summary breadcrumb shows the
full chain; **② Add resources →** confirms. New resources land in the setup
RG (not a role default), and AWAF mode is stamped onto Front Door /
Application Gateway config when added (App Gateway also gets `WAF_v2` SKU
unless Off) and re-applied to existing entry nodes when changed in Setup —
Prevention blocks SQLi in simulation, Detection logs only. Toolbar chip is
**🛡 AWAF** and stays in sync. Setup persists in user projects
(`setup:{management_group_id,subscription_id,resource_group_id,awaf_mode}`,
server-validated chain, broken chain = 422; `controls.waf` follows AWAF
Prevention). Presets/labs keep their own hierarchy and are not gated.

## Managed Disk + data disks (M3, 27 Dec 2026)
**Managed Disk** is a canvas resource (palette, registry type
`azure.managedDisk`): inspector disk type (Premium SSD / Standard SSD /
Standard HDD) + size GB (1–32767). Attach/detach to a VM from either
inspector (or drag VM → disk); the attachment carries LUN + host caching
(None/ReadOnly/ReadWrite) and the VM inspector lists its attached data
disks. Validation (simcore + canvas summary): a disk attached to more
than one VM is an error, LUNs must be unique per VM, size/type/caching
bounds are checked, an unattached disk warns. Save/import round-trips
disk + attachment in schema v3 topology; the VM OS-disk fields remain
separate. Bicep exports `Microsoft.Compute/disks` plus the exact
`storageProfile.dataDisks` TODO entry (the VM resource itself is still a
TODO); Terraform exports `azurerm_managed_disk` plus the
`azurerm_virtual_machine_data_disk_attachment` TODO snippet. Cost: no
baseline meter is mapped for managed disks, so the estimate reports
MISSING for `disk-storage` — never guessed from size/type.

## VPN/NVA canvas + directional peering (M3, 27 Dec 2026)
**VPN Gateway** (`azure.vpnGateway`, SKU select), **Local Network
Gateway** (on-premises device IP + address prefixes + modelled test
host IP), **VPN Connection** (tunnel connected/disconnected + BGP) and
**NVA** (`azure.virtualAppliance`, private IP + IP-forwarding toggle)
are canvas resources. A route's VirtualAppliance next hop can pick an
NVA by name (its IP fills the next-hop field). Test mode endpoints
include NVAs and each LNG's on-premises test host, so the hybrid path
is runnable: a disconnected tunnel or forwarding-off NVA fails the
ping honestly (simcore-0.8.0). Validation is plain English: a VNet
with a VPN gateway but no subnet named exactly `GatewaySubnet`
(/27 or larger recommended, NSG unsupported there) warns; LNG
prefixes must be valid CIDRs and contain the test host; peering
gateway-transit conflicts (both flags on one half, use-remote-gateways
with its own gateway, more than one remote-gateway peering) are
errors, incomplete transit warns. **Peering flags are directional**
(local→remote and remote→local halves, edited separately); legacy
flat-flag saves migrate on load. Bicep exports both peering directions
with their directional flags, plus `virtualNetworkGateways` /
`localNetworkGateways` / `connections` (shared key = secure deploy-time
parameter, gateway public IP = TODO) and the NVA NIC with
`enableIPForwarding`; Terraform also emits both peering directions.
Cost: VPN gateway prices via the catalog `vpn-gateway` baseline
(VpnGw1AZ); LNG/connection/NVA stay unpriced, never guessed.

## Phase 1 simulation accuracy (28 Dec 2026, simcore-0.9.0)
Three Stage 11 gaps closed, semantics verified on Microsoft Learn
28 Dec 2026 (tests/test_phase1_simulation_accuracy.py):
**protocol Any normalisation** completed — NSG rules, Azure Firewall
network rules (incl. ARM `protocols: ["Any"]` array), snapshot
import and Bicep/Terraform/Markdown export all treat Any as `*`;
**service-endpoint routes** — subnet `service_endpoints[]`
(`Microsoft.Storage` etc., GA list per Learn) adds
`VirtualNetworkServiceEndpoint` routes only on that subnet, preferred
over BGP and not overridable by a UDR; service prefixes are
Microsoft-managed, so endpoints match only modelled prefixes (entry
`prefixes` or topology `service_tag_prefixes`), unmodelled =
placeholder + named INDETERMINATE note, never invented ranges (no
canvas editor yet; endpoints round-trip via topology import/export);
**arm_type registry** — all 18 MVP Azure types now carry their
Learn-verified ARM type, catalog/core/hybrid/NVA stay MISSING.

## Phase 3 playhead/hierarchy UX (28 Dec 2026)
Simulation playback now syncs one playhead across canvas, timeline and
live hop status: direct hop nodes highlight strong, containment
ancestors (subnet/VNet boxes) and the NSG/route table a hop evaluated
highlight soft, timeline hops are keyboard-operable buttons with
`aria-current="step"` (Arrow/Home/End move the playhead), Step
disables at the last hop and playback offers Replay. A labelled
hierarchy breadcrumb above the canvas (management group ->
subscription -> resource group -> region -> selected resource's
containment) follows selection and wraps on phone; the setup panel
crumb and hierarchy explorer highlight the selected chain the same
way. Detail: `docs/architecture/PHASE3_PLAYHEAD_HIERARCHY_20261228.md`.

## Terraform export validation (M3, 27 Dec 2026)
The Terraform (azurerm) export is `terraform fmt`-canonical and is
validated in CI: `scripts/terraform_validate.sh` generates Terraform
for a representative topology (`frontend/src/terraformFixture.ts` —
hub/spoke VNet + subnet, NSG augmented comma-list rules + service
tags incl. regional `Sql.SoutheastAsia`, route table with
VirtualAppliance/Internet hops + subnet association, peering in both
directions with directional flags, managed disk + attachment TODO
snippet) using the real exporter, then runs `terraform fmt -check`,
`terraform init -backend=false` and `terraform validate` with
Terraform 1.17.3 (pinned in CI) against azurerm 4.81.0 (pinned in the
script). No Azure credentials, no plan, no apply — validate checks
HCL + provider schema only. Locally without a terraform binary the
script prints an honest SKIP (brace-balance syntax sanity only, never
labelled validate); CI sets `TF_REQUIRED=1` so a missing binary fails
the gate. A design whose values are still TODO comments will not
validate until they are filled in — that is deliberate, nothing is
invented to make it pass.

## Dynamic connection web (22 Dec 2026)
Links are curved SVG paths whose DOM is preserved across renders: new links
draw progressively source -> target (staggered on preset/project/lab load),
removed links retract, curve control points spring while nodes are dragged,
and a subtle pulse shows direction. Link mode shows a dashed rubber-band
preview following the pointer before the second node is chosen (click-click
or drag-release both connect). Adding a device connects only that node to
nearest adjacent-tier neighbours and preserves manual links instead of
rebuilding the whole web. `prefers-reduced-motion` disables draw/spring/pulse.

## Per-resource config (22 Dec 2026)
Tap a node -> inspector **⚙ Configure**: real-world settings per resource for
all 47 playable services (`app/resource_config.py`, `GET /api/config-schemas`).
Network: VNet address space/subnet CIDR (validated, overlap = finding), DNS,
Firewall SKU/threat-intel, App Gateway SKU + WAF mode + capacity, VPN SKU/
active-active/BGP, Bastion SKU, NAT/public IP/LB/Front Door options.
App Service: plan SKU, runtime, instances, HTTPS only, public network access,
VNet integration, managed identity, zone redundancy. Data/messaging/ops:
public access, redundancy/backup, HA mode, tiers, soft delete/purge protection.
Defaults are simulation-neutral (`inherit` = global control chip); an explicit
per-resource setting overrides the chip in flow/attack simulation (WAF
Prevention blocks SQLi, Detection does not; public access Disabled blocks
exfil; managed identity blocks stolen-secret; zone-redundancy Disabled makes
the node zonal). Config is validated server-side (unknown key/value/CIDR ->
422), stored in user projects (export/import included), accepted by REST +
MCP node inputs, and App Service/VMSS instance count scales the cost baseline.
Configured nodes show a ⚙ badge on canvas. Educational model, not a template.

## MCP + API (22 Dec 2026)
REST/OpenAPI: `/api/*`, docs at `/docs`, schema at `/openapi.json`.
MCP: Streamable HTTP at `/mcp` (official Python SDK `mcp>=2.4,<3`, stateless
JSON), same container — exposure decision in "Deployment truth" above.
Tools (all read/simulate only, structured output): `playground_info`,
`catalog_search`, `catalog_get`, `list_regions`, `region_availability`,
`region_communication`, `list_presets`, `list_scenarios`,
`get_scenario` (answer removed), `validate_design`, `simulate_design`,
`run_scenario` (ephemeral, never writes SQLite). Resources:
`azure://catalog`, `azure://catalog/{service_id}`, `azure://scenarios`,
`azure://presets`, `azure://regions`. Prompts: `design_review`, `az700_lab`.
Safety: no Azure/ARM calls, no credentials, no shell/file tools, bounded
inputs (<=100 nodes, 256 KiB body), DNS-rebinding protection with explicit
Host/Origin allowlist (Pi LAN/Tailscale/localhost; override
`MCP_ALLOWED_HOSTS` / `MCP_ALLOWED_ORIGINS`, wildcards refused at startup).
Client example: `{"mcpServers":{"azure-playground":{"url":"http://<host>:8030/mcp"}}}`

## Cost estimate (22 Dec 2026)
`POST /api/cost {nodes, region, currency}` + Cost $/mo card. Azure Retail
Prices API (public, no auth/credentials), SQLite cache 24h, stale labelled.
Baseline meter per service only (32 mapped, assumption shown per line),
PAYG Consumption, 730 h/month, USD default, region follows Region A.
Usage-metered services (Key Vault, Storage, Functions, DNS, Monitor, ...)
are MISSING/excluded, never guessed; total shows priced/total nodes.
ESTIMATE only — excludes usage, egress, support, licensing, tax, discounts.
Deterministic fetch+math: runtime stays 0-token, no LLM.

## Icons (22 Dec 2026)
Official Microsoft Azure architecture icons V25, unmodified, product name beside icon
(draw.io style) in canvas/palette/inspector: `app/static/icons/` + `NOTICE.txt` +
`manifest.json`, regenerate via `scripts/fetch_icons.py`. 117/125 catalog services;
8 have no exact-service icon in the pack (Microsoft Entra ID, Microsoft Fabric,
Azure Data Lake Storage, Microsoft Purview, Azure Health Data Services, Azure
Cloud HSM, Azure Managed Lustre, Azure Fluid Relay) -> generic glyph fallback,
never a sibling/legacy service's icon. Terms: diagrams/training/documentation only (Learn icons page).

## Hover scope cards (22 Dec 2026)
Hover/focus any icon (canvas or palette) -> quick card: one-line purpose +
🌐 Global / 📍 Regional pill + AZ model. Scope derives from validated az_model
only (nonregional -> global; playable else regional; catalog-only -> MISSING,
never guessed). Palette badge G/R/? for scanning; inspector shows scope tag.
Counts: 5 global, 42 regional, 78 scope-MISSING.

## UI v3 polish (22 Dec 2026)
Gradient header, tinted AZ columns (blue/violet/teal, hatched red when down),
icon tiles with hover lift, pill toolbar/scores, glass predict card, focus rings,
reduced-motion, mobile toolbar scroll. Still minimal English, icon-first.

## UI v2 (22 Dec 2026) — English, icon-first
Packet Tracer style canvas (drag devices from bottom palette, link tool, packet animation, event table) + AWS Skill Builder style lab rail (5 labs, predict → reveal → check). Minimal text; detail in inspector / Why / Check.

## Prototype components (dynamic-v1, 22 Dec 2026)
1. **Docs-validated catalog** (`app/catalog.json`) — role + AZ model + source + checked date per service.
   Phase 2 expansion 28 Dec 2026: +32 catalog-only services (125 total, 47 playable) diffed against the official Azure product directory, each with verified category + Microsoft Learn docs link; AZ model/simulation MISSING. Diff + remaining gap: `docs/architecture/CATALOG_EXPANSION_20261228.md`.
2. **Scenario-as-data** (`app/scenarios/*.json`) — what-if question, initial state, injects, predict A/B/C, facts+provenance, debrief. New scenario = new JSON, no engine change. Validate with expert-dynamic-web-programming `scenario_check.py`.
3. **Pure simulation engine** (`app/engine.py`) — deterministic state → flow/attack/failure event log; control toggles flip outcomes.
4. **Region/AZ canvas** (workspace frontend, `frontend/`) — AZ 1–3 + global lane, tap-to-move, animation is a view over the log, step scrubber, reduced-motion respected. (Originally the classic `app/static/index.html`; removed 23 Dec 2026, see UI cutover above.)
5. **Control toggles** — WAF, Private Endpoint, Private DNS link, Managed Identity, DDoS, Backup.
6. **Event log + text twin** — numbered steps from the same log (accessibility/shareable).
7. **Predict → reveal → debrief** — grading vs simulated outcome, quiz, teach-back, weak-area tag.
8. **SQLite persistence** — user simulation projects (`/api/projects`: nodes+edges+controls+regions+sim setup, duplicate/export/import JSON) + saved designs + scenario runs (`/api/runs`) + simulation runs (`/api/simulation-runs`: persisted diagnostics/lab validations, replayable, latest 100/session). Drag device from palette into an AZ (touch+mouse), drag node to 🗑 to detach (undo toast).

Scenarios: `az2-down-web`, `sqli-waf`, `private-endpoint-dns`, `azure-landing-zone`, `multi-region`.
API: `/health` `/mcp` `/docs` `/api/catalog` `/api/presets` `/api/components` `/api/scenarios[/{id}[/run]]` `/api/simulate` `/api/designs` `/api/projects` `/api/validate` `/api/runs` `/api/regions[/{id}/availability]` `/api/regions/{a}/communication/{b}` `/api/config-schemas` `/api/cost` `/api/diagnostics/{ping|traceroute|tcp|http|dns|effective-routes|nsg-trace}` `/api/simulation-runs[/{id}[/replay]]` `/api/mvp-labs[/{id}[/validate]]`.
Run: docker compose up -d --build · Tests: pytest tests/ · Refresh diff: scripts/catalog_refresh.py (report only)
Next: see docs/engineering/MVP_BACKLOG.md (Phase 0 + simcore slice approved 23 Dec 2026).
GitHub: `muhammadDaffaa/microsoft-azure-playground` (snapshot pushes; no CI
workflow — removed 23 Dec 2026 because the Muse GitHub App lacks workflows
permission, which blocked every push containing `.github/workflows/`).
Tests run locally (`pytest tests/`); deployment is manual/approved
(public VM or private Pi profile).

## World regions + multi-region lab (22 Dec 2026)
🌍 World view: all 60 public-cloud regions (Learn regions list snapshot in
`app/regions.py`: AZ count, paired region, location, geography, restricted/
preview flags), grouped Americas/Europe/Middle East/Africa/Asia Pacific.
Pick Region A (canvas + palette availability) and Region B; communication
diagram shows Front Door global entry, Global VNet Peering, Virtual WAN
inter-hub, and per-service replication. Service availability is a category
MODEL (foundational = all GA regions, mainstream = recommended/AZ regions,
strategic = demand-driven, nonregional = global, unmapped = MISSING) — not a
per-product guarantee; exact status via Products available by region.
Palette badge ✓/◐/?/🌐 per selected region; hover + inspector show label/why.
Lab `multi-region` + preset `multi-region`; API `/api/regions`,
`/api/regions/{id}/availability`, `/api/regions/{a}/communication/{b}`.
Runtime stays local-only: snapshot data, no network, 0 token.

## Visual Management Group / Landing Zone (22 Dec 2026)
Header **🏛 Landing Zone** opens a nested-box visual of the live hierarchy:
Tenant Root Group -> Management Groups (Platform blue / Landing Zones green /
Sandbox amber) -> Subscriptions (dashed) -> Resource Groups -> resource icon
chips (tap a chip to inspect it on canvas, ✏️ renames in place). Policy/RBAC
inheritance chips on top. **＋ ALZ template** idempotently adds the CAF split
(Platform: Identity/Management/Connectivity subscriptions + RGs; Landing
Zones: Corp/Online; Sandbox; Decommissioned) without touching existing
nodes/hierarchy — Save project persists it. English, icon-first, runtime
still 0-token.

## Resource group region (22 Dec 2026)
Every resource group carries a `region_id` (60-region snapshot, validated
server-side; unknown region = 422, missing defaults to project Region A,
pre-existing projects backfilled on load). Change it from the 📍 select in
the hierarchy tree or the Landing Zone visual; inspector breadcrumb + RG
dropdown show it. RG region = metadata home — resources inside can live in
other regions (ARM overview). New/ALZ-template RGs inherit Region A.
Persisted in user projects (save/duplicate/export/import).
