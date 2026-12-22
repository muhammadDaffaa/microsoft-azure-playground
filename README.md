# Azure Architecture Playground — dynamic prototype (Pi)
FastAPI + SQLite + static canvas. LAN/Tailscale only (192.168.1.6:8030, 100.72.191.116:8030), no public/Funnel, no Azure credentials.
Playable = AZ-700 scope first (47 of 93 catalog), catalog-only rows labelled, simulation behaviour MISSING not invented.
Catalog AZ models verified 22 Dec 2026 vs Microsoft Learn (see scripts/build_catalog.py).

## ① Landing Zone setup first + Well-Architected Framework (22 Dec 2026)
Header **① Setup** (auto-opens on **＋ New** project; resources cannot be
added until confirmed): step 1 Management Group -> 2 Subscription
(filtered by MG) -> 3 Resource Group (filtered by subscription) ->
4 Region (60-region select; sets the RG region + canvas Region A) ->
5 **Azure Well-Architected Framework (WAF) focus**: Balanced or one of
the five pillars — Reliability, Security, Cost Optimization, Operational
Excellence, Performance Efficiency (Microsoft Learn pillars page, checked
22 Dec 2026). Each level has **＋ New** (created under the selected
parent); **＋ ALZ template** populates the CAF Platform / Landing Zones /
Corp / Online / Sandbox structure first. Summary breadcrumb shows the
full chain; **② Add resources →** confirms. New resources land in the
setup RG (not a role default). Setup persists in user projects
(`setup:{management_group_id,subscription_id,resource_group_id,waf_focus}`,
server-validated chain, broken chain = 422; legacy `awaf_mode` projects
migrate to `waf_focus:"balanced"`). Presets/labs keep their own hierarchy
and are not gated.

**WAF scoring:** `/api/validate` returns `well_architected` — all five
pillars scored 0-100 from deterministic checks over the modelled design
(AZ spread, backup, Web Application Firewall Prevention, private data,
managed identity, elastic scale, premium-tier review, observability,
governance, horizontal scale, cache...), each with evidence/gaps. The
inspector shows pillar bars + top gaps; toolbar shows WAF overall +
weakest pillar. Focus pillar counts double in the overall. This is a
Playground rubric, **not an official Microsoft score**; budgets,
utilisation, SLOs and load-test results are MISSING evidence. WAF here
is the framework — the Azure **Web Application Firewall** product stays
the 🛡 Web Firewall toolbar control + per-resource config on Front Door /
Application Gateway.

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
JSON), same LAN/Tailscale-only container — no new port, no public/Funnel.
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
Client example: `{"mcpServers":{"azure-playground":{"url":"http://100.72.191.116:8030/mcp"}}}`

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
`manifest.json`, regenerate via `scripts/fetch_icons.py`. 91/93 catalog services;
Microsoft Entra ID + Microsoft Fabric are in separate Microsoft packs -> generic
glyph fallback. Terms: diagrams/training/documentation only (Learn icons page).

## Hover scope cards (22 Dec 2026)
Hover/focus any icon (canvas or palette) -> quick card: one-line purpose +
🌐 Global / 📍 Regional pill + AZ model. Scope derives from validated az_model
only (nonregional -> global; playable else regional; catalog-only -> MISSING,
never guessed). Palette badge G/R/? for scanning; inspector shows scope tag.
Counts: 5 global, 42 regional, 46 scope-MISSING.

## UI v3 polish (22 Dec 2026)
Gradient header, tinted AZ columns (blue/violet/teal, hatched red when down),
icon tiles with hover lift, pill toolbar/scores, glass predict card, focus rings,
reduced-motion, mobile toolbar scroll. Still minimal English, icon-first.

## UI v2 (22 Dec 2026) — English, icon-first
Packet Tracer style canvas (drag devices from bottom palette, link tool, packet animation, event table) + AWS Skill Builder style lab rail (3 labs, predict → reveal → check). Minimal text; detail in inspector / Why / Check.

## Prototype components (dynamic-v1, 22 Dec 2026)
1. **Docs-validated catalog** (`app/catalog.json`) — role + AZ model + source + checked date per service.
2. **Scenario-as-data** (`app/scenarios/*.json`) — what-if question, initial state, injects, predict A/B/C, facts+provenance, debrief. New scenario = new JSON, no engine change. Validate with expert-dynamic-web-programming `scenario_check.py`.
3. **Pure simulation engine** (`app/engine.py`) — deterministic state → flow/attack/failure event log; control toggles flip outcomes.
4. **Region/AZ canvas** (`app/static/index.html`) — AZ 1–3 + global lane, tap-to-move, animation is a view over the log, step scrubber, reduced-motion respected.
5. **Control toggles** — WAF, Private Endpoint, Private DNS link, Managed Identity, DDoS, Backup.
6. **Event log + text twin** — numbered steps from the same log (accessibility/shareable).
7. **Predict → reveal → debrief** — grading vs simulated outcome, quiz, teach-back, weak-area tag.
8. **SQLite persistence** — user simulation projects (`/api/projects`: nodes+edges+controls+regions+sim setup, duplicate/export/import JSON) + saved designs + scenario runs (`/api/runs`). Drag device from palette into an AZ (touch+mouse), drag node to 🗑 to detach (undo toast).

Scenarios: `az2-down-web`, `sqli-waf`, `private-endpoint-dns`.
API: `/health` `/mcp` `/docs` `/api/catalog` `/api/presets` `/api/components` `/api/scenarios[/{id}[/run]]` `/api/simulate` `/api/designs` `/api/projects` `/api/validate` `/api/runs`.
Run: docker compose up -d --build · Tests: pytest tests/ · Refresh diff: scripts/catalog_refresh.py (report only)
Phase 2: PNG/Markdown export, catalog to 200+.
GitHub: private repo `muhammadDaffaa/azure-playground`; CI (`.github/workflows/ci.yml`)
runs pytest + JSON validation + Docker build on push/PR. Deploy stays Pi-side
(LAN/Tailscale only) — CI does not deploy.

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
