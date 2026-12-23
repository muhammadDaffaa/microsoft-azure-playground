# Existing Project Audit — Phase 0

Audit date: 23 Dec 2026. Environment: Muse agent environment (Linux VM)
with filesystem, shell, and browser access — not a chat-only environment.
Repository audited directly at `~/workspace/azure-playground`.
Deployed site checked at https://azureplayground.eastasia.cloudapp.azure.com/
(root page reachable, title "Microsoft Azure Playground"; read-only interactive
browser audit completed 23 Dec 2026, no state mutated).
No secrets, tokens, or private environment values are reproduced here.
No production code was modified during this audit.

## Repository facts (verified)

- Branch `master`, clean working tree, HEAD `aed67f0`
  ("Title metadata: OG/Twitter tags, remove Azure Lab/AZ-700 remnants").
  Recent history shows the move from Raspberry Pi (LAN/Tailscale) to a public
  Azure VM: `45660c7` anonymous session-cookie isolation, `58ddcc3` inner
  services/downtime reroute, `aed67f0` public metadata.
- Stack: Python 3.13, FastAPI + Uvicorn, MCP Python SDK (`mcp>=2.4,<3`),
  SQLite, vanilla JS/SVG single-page frontend. No Node, no frontend build,
  no package.json, no lockfile. Dependencies: `requirements.txt`
  (fastapi, uvicorn, mcp), `requirements-dev.txt` (+ pytest, httpx), version
  ranges only — no pinned lock.
- Size: ~7,000 lines across app/tests/scripts. Largest files:
  `app/static/index.html` 1,544 lines / ~107 KB (all CSS + JS + markup in one
  file), `app/catalog.json` 1,396 lines, `app/main.py` 577, `app/engine.py` 571,
  `app/resource_config.py` 543, `app/mcp_api.py` 368.
- Deployment: `Dockerfile` (python:3.13-slim, uvicorn :8000),
  `docker-compose.yml` binds two host IPs :8030 (Pi LAN/Tailscale addresses —
  stale for the Azure VM deployment; VM compose overrides are not in this repo,
  status `UNVERIFIED`). CI: GitHub Actions on push/PR — pytest, JSON
  validation, Docker build; `contents: read`; CI does not deploy.
- Persistence: SQLite under `DATA_DIR`; tables `designs`, `projects`,
  `scenario_runs`, each with an `owner` column added by an inline migration.
  Projects/designs/runs are stored as JSON blobs. No schema-version field, no
  migration framework.
- Auth: none by design for the public deployment. Anonymous session cookie
  (`pg_session`, HttpOnly, SameSite=Lax, Secure on HTTPS, 180-day) scopes
  projects/designs/runs per visitor when `PUBLIC_SESSIONS=1`; owner stored as
  SHA-256 of the token. Cap 50 saved items per session. Private mode (flag off)
  is one shared workspace.
- API: REST under `/api/*` (catalog, config-schemas, presets, regions +
  availability/communication, designs CRUD, projects CRUD + duplicate,
  validate, components, scenarios + run, runs, simulate, cost), `/health`,
  OpenAPI at `/docs`, MCP Streamable HTTP at `/mcp` (12 read/simulate-only
  tools, resources, prompts; Host/Origin allowlist, wildcards refused;
  ≤100 nodes, 256 KiB body bound).
- Only outbound call: Azure Retail Prices API (public, unauthenticated),
  cached 24 h in SQLite, labelled ESTIMATE. No Azure credentials anywhere in
  the design. Runtime is deterministic and LLM-free.

## What works today (verified in source)

1. **Catalog**: 93 services; 47 "playable" with docs-validated AZ model/scope,
   purpose, source URL, checked date (22 Dec 2026); 46 catalog-only honestly
   labelled behaviour `MISSING` and not placeable/simulatable. 91/93 have
   official Microsoft icons (unmodified, NOTICE + manifest present).
2. **Canvas**: Region with AZ 1–3 columns + global lane; drag from palette,
   drag between AZs, detach with undo, small +/− corner controls, manual link
   tool with rubber-band preview, curved SVG links preserved across renders,
   reduced-motion support, rename, hierarchy tree + Landing Zone visual,
   setup-first flow (MG → Subscription → RG → Region + AWAF mode).
3. **Per-resource config**: schemas for all 47 playable services, server-side
   validation (unknown key/value/CIDR → 422), config actually flips simulation
   outcomes (WAF mode, public access, managed identity, zone redundancy,
   CIDR overlap finding). VNet has one `address_space` + one `subnet_prefix`
   text field with subnet-inside-VNet validation.
4. **Simulation (architecture what-if)**: pure deterministic engine
   (`app/engine.py`, no I/O/clock/randomness beyond recorded seed) producing an
   event log; tier-order flow (entry → security → network → compute →
   messaging → data → ops), five attack classes vs controls, AZ-down and
   per-node downtime with reroute, inner-workload model (instances/pods/VM web
   server), scores, HTML preview, text twin. Same log drives animation + text.
5. **Labs**: 5 scenario JSON files (AZ 2 down, SQLi vs WAF, Private Endpoint
   DNS, Landing Zone, multi-region), predict → reveal → debrief, answers not
   leaked pre-prediction, runs recorded per session.
6. **Regions/cost**: 60-region snapshot with AZ counts/paired region,
   category-based availability model honestly labelled, multi-region
   communication view; cost ESTIMATE with 32 mapped baseline meters,
   usage-only services `MISSING`, exclusions stated.
7. **Projects**: create/save/save-as/duplicate/delete/export/import JSON,
   hierarchy + setup persisted and server-validated, localStorage draft cache.
8. **Tests**: 38 test functions across engine, API, MCP, regions, pricing,
   resource config, dynamic links, public sessions. Not executed in this audit
   environment (pytest/fastapi not installed here; installing dependencies is
   outside this documentation stage) — CI is the executing evidence, status of
   the latest CI run `UNVERIFIED` from this environment.

## Deployed site vs repository (verified 23 Dec 2026, read-only)

The deployed site is **ahead of this repository** and is not reproducible from
HEAD `aed67f0`:

- Deployed palette header reads "CATALOG · 103 · 53 playable · 50 missing"
  with categories Networking 18, Compute 17, Data 18, Security 16, Ops 20,
  Global 3, Hybrid 11 (category counts as displayed sum above 103 — itself a
  UI inconsistency). Repository catalog is 93 rows / 47 playable / 46
  catalog-only, with no Hybrid category. **Source of truth for the deployed
  build is `MISSING` in this repo** — the VM build must be reconciled
  (commit the deployed source or redeploy from repo) before implementation
  work, or every later diff is untrustworthy.
- Observed deployed behaviour otherwise matches the repo's architecture:
  Build/Simulate modes, World/Setup/Landing Zone dialogs, hierarchy rail,
  5 labs, 5 free-build presets, AZ-column canvas with curved wires, inspector
  with per-resource Configure, Flow/Attack/AZ-2-down/Link controls, step log
  (Flow run: Front Door → Key Vault → App Service 1 → SQL DB → "Flow
  survives", 5/5), findings panel, cost ESTIMATE $245/mo priced 5/6 nodes,
  "Independent lab — not Microsoft" and "Catalog-only = behaviour MISSING"
  notices. No sign-in control; no page error banner observed.
- Palette searches on the deployed site confirm the core gap: **NSG, subnet,
  NIC, route table/UDR, VNet peering, ping, traceroute, and TCP diagnostics
  are not first-class resources/tools** ("No match"); they appear only in
  descriptive text (VNet/Network Watcher descriptions, lab subtitles).
  DNS exists as resources (Resolver playable; private/public zones MISSING),
  not as a lookup diagnostic.
- Minor deployed inconsistency: a node's resource group region (Israel
  Central) disagreed with inspector availability/canvas region (Indonesia
  Central) in the restored draft inspected.
- Mobile viewport was not tested in this audit (`UNVERIFIED`); desktop layout
  is a dense three-area app with bottom palette.

## Gaps against the target product (the transformation delta)

| Target capability | Current state |
|---|---|
| Subnet / NIC / NSG / Route Table / UDR / VNet Peering as resources | Absent from catalog and config schemas. No `nsg`, `subnet`, `route table`, `peering`, `ping`, `traceroute` anywhere in the frontend. |
| IP addressing (allocation, conflicts, overlap across VNets) | Single VNet CIDR + single subnet prefix text; overlap finding exists between VNet nodes only. No NIC IPs. |
| Packet-level simulation (source → destination, hop decisions) | Tier-flow model picks a representative node per tier. Edges are stored in projects but **the simulate API does not receive edges at all** — wiring is visual only today. This is the single largest semantic gap. |
| Routing engine (system routes, UDR, longest-prefix, peering/gateway propagation) | Absent. Hub-spoke preset is a node arrangement, not routed connectivity. |
| NSG evaluation (priority, defaults, subnet+NIC order) | Absent. |
| Diagnostics (ping/traceroute/DNS/TCP/effective routes) | Absent. DNS exists only as Private Endpoint DNS lab logic + zone config fields. |
| Simulation controls (pause/resume/stop/speed/packet inspector) | Run + step scrubber over a precomputed log; no pause/speed/packet inspector. |
| Canvas: zoom/pan/minimap/multi-select/group/copy-paste/redo | Absent (detach-undo only). Fixed AZ-column layout, no free topology space, no nested VNet/subnet containers. |
| Hybrid (on-prem site, LNG, tunnel state) | VPN/ExpressRoute gateway nodes exist as catalog/config items; no on-prem model, no tunnel, no route propagation. |
| Run snapshots / deterministic replay of user designs | Scenario runs store log; user simulations are not stored with a configuration snapshot/version. |
| IaC export (Bicep) | Absent (previously listed as on-hold next step). |

## Incomplete / broken / stale (evidence-based)

- **README is stale**: states "ON HOLD", "Raspberry Pi, LAN/Tailscale only, no
  public exposure", while HEAD is a public VM deployment with OG metadata.
  `app/mcp_api.py` header and `/api/components` repeat LAN/Tailscale-only and
  "SQLite (Pi)" claims. Documentation truth must be reconciled before any
  public-facing claim is trusted.
- **MCP allowlist defaults are Pi hostnames/IPs.** On the public VM, `/mcp`
  will reject the public host unless `MCP_ALLOWED_HOSTS/ORIGINS` are set in
  the VM environment (`UNVERIFIED` — VM env not in repo). Either MCP is
  intentionally private-only (document it) or the allowlist needs the public
  host added deliberately.
- **Compose file in repo binds Pi IPs**; the actual VM deployment definition
  is not versioned here. Deployment reproducibility from repo alone: `MISSING`.
- **No dependency lockfile**; ranges (`fastapi>=0.115,<1`, `mcp>=2.4,<3`) make
  builds non-reproducible. Dockerfile runs as root, no healthcheck.
- **Public-write surface**: anonymous visitors can create up to 50
  projects/designs each; no rate limiting, no CAPTCHA, no abuse controls in
  app code (edge/VM controls `UNVERIFIED`). SQLite single-writer under public
  load is a known ceiling.
- **Frontend monolith**: 107 KB single HTML file with inline `onclick`
  handlers and global state; no modules, no types, no frontend tests
  (dynamic-links tests assert on source strings). Every canvas feature added
  here compounds regression risk.
- Catalog-only rows (46) carry `claim_status: UNVERIFIED` and
  `az_model: see-source` — honest, but they inflate palette breadth beyond
  behaviour. Palette already separates them; keep that honesty in the redesign.

## Reusable vs rebuild

**Retain and build on**: deterministic pure-engine pattern + event log + text
twin; catalog provenance discipline; per-resource config schema approach;
scenario-as-data labs; hierarchy/setup model; regions snapshot; pricing
estimate with MISSING discipline; MCP read/simulate surface; anonymous session
isolation; SQLite persistence; FastAPI modular-monolith shape.

**Rebuild**: canvas interaction layer (nested containers, ports, zoom/pan,
undo/redo) — the AZ-column layout cannot express VNet ⊃ Subnet ⊃ NIC;
simulation semantics for networking (new core beside the tier-flow engine,
which stays for architecture labs); frontend code structure (modules + types);
project schema (versioned, typed resources/connections instead of node/edge
pairs); README/deployment docs truth.

**Retire**: nothing outright. The tier-flow engine is renamed in-product to
architecture what-if so it is never confused with packet simulation.
