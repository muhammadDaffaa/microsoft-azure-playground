# Azure Playground — Re-audit & Next Sprint (Phase A)

Date: 23 Dec 2026. Scope: audit + design only. No application code changed, no deploy, no production configuration changed, no dependencies added. Production access was GET only.

## Executive summary

1. Production and repository now agree on catalog 93 / playable 47; the old 103/53 note is stale.
2. The deployed source cannot be proven byte-identical from public GET endpoints alone; `/openapi.json` returns 404 in production vs 200 locally, so image/source identity remains UNVERIFIED.
3. Simcore is real and deterministic, but D1–D7 are all confirmed defects; several teach the opposite of Azure.
4. The current UI never calls `/api/diagnostics/*`; network simulation is API/MCP-only.
5. Project schema v2 cannot save nested subnet/NIC/NSG/route-table/peering topology.
6. ADR-002 (React + TypeScript + React Flow + Zustand, strangler) is directionally correct but still PROPOSED.
7. Registry is too thin for schema-driven editors: keys only, incomplete ports/containment, null docs URLs.
8. Docs overclaim UDP, gateway transit, and SIMULATABLE scope; SIMULATION_ENGINE still says PROPOSED.
9. Phase B order must be B0 source/CI, B1 engine defects, B2 schema v3, B3 workspace slice.
10. Stop after this report; Phase B requires explicit `APPROVED: <step>`.

## 1. Production vs repository reconciliation

### Repository truth

- Branch `master`, HEAD `f82edcc` (“Remove CI workflow…”); previous simcore commits `40e230f`, `206c798`, `c0a2bf4`, `5ef58cf` (`git log --oneline -5`).
- Working tree at audit time was already dirty: modified `.gitignore`, untracked `docs/engineering/POST_IMPLEMENTATION_AUDIT_20261223.md`, untracked `frontend/` from the parallel approved React migration. This audit did not treat `frontend/` as committed source.
- Engine: architecture engine in `app/engine.py`; simcore `ENGINE_VERSION = "simcore-0.2.0"` (`app/simcore/traffic.py:24`).
- Catalog: `app/catalog.json`, 93 services / 47 playable (health + catalog payload agree).
- Registry: `app/registry.py:106-129` builds 93 catalog types + 17 MVP network types = 110 types; backlog says 16 MVP types (`docs/engineering/MVP_BACKLOG.md:18-19`) — DOC-MISMATCH.
- API: FastAPI in `app/main.py` (758 lines); diagnostics POST routes at `app/main.py:693-726`; MCP read/simulate tools in `app/mcp_api.py`, diagnostics tools at `app/mcp_api.py:304-320`.
- DB: SQLite tables `designs`, `projects`, `scenario_runs` created at `app/main.py:203-205`, plus owner/session columns added by migration code in the same module. No diagnostics-run persistence table.
- Container: `Dockerfile` python:3.13-slim, non-root `playground`, `DATA_DIR=/data`, healthcheck `/health`. Compose files `docker-compose.yml` and `docker-compose.public.yml` bind `./data:/data`; public profile is the VM template. Env values were not printed.
- Tests: `.venv/bin/pytest -q` → **72 passed in 10.83s** (23 Dec 2026).

### Production GET checks (23 Dec 2026)

Production: https://azureplayground.eastasia.cloudapp.azure.com/

| Endpoint | Result |
|---|---|
| `GET /health` | ok; catalog 93, playable 47, scenarios 5, regions 60, config_schemas 47, MCP present |
| `GET /api/catalog` | count 93; ID set matches repo catalog |
| `GET /api/registry` | type IDs match repo registry build (93 catalog + 17 MVP) |
| `GET /api/config-schemas` | 47 playable schemas; keys match repo |
| `GET /api/presets` | preset IDs match repo (`web-3tier`, hub-spoke, landing zone, multi-region, private API) |
| `GET /api/scenarios` | 5 scenario IDs match repo scenario files |
| `GET /openapi.json` | **404 production vs 200 local** (OpenAPI 3.1.0, 30 paths) — cause UNVERIFIED: edge proxy block or deployed build difference |
| `GET /` | served page title “Azure Playground”; rendered title/markers match; raw production checksum MISSING, byte-identity UNVERIFIED |

Conclusion: the documented 103/53 production-ahead discrepancy is resolved at the data level. There are no longer six extra playable + four extra catalog-only entries to name; production now serves 93/47. What remains UNVERIFIED is exact deployed source identity (commit/image digest/file checksums). Do not overwrite production from repo until B0 recovers or waives that source.

Read-only VM commands for owner (names only, no secret values):

```bash
docker ps --format '{{.Names}} {{.Image}} {{.Status}}'
docker inspect <app-container> --format '{{.Image}} {{.Config.Image}}'
docker image inspect <image-id> --format '{{.Id}} {{.RepoDigests}}'
# inside app container or bind-mounted app dir:
sha256sum app/main.py app/engine.py app/registry.py app/catalog.json app/static/index.html
sha256sum app/simcore/*.py
docker compose ps
docker compose config --services
env | cut -d= -f1 | sort   # names only
```

## 2. Source-code health

- Simcore is pure Python, no I/O imports in traffic path; deterministic event stream with logical time (`app/simcore/traffic.py:140-157`).
- Frontend is one 1,544-line static file (`app/static/index.html`); it calls catalog/config/presets/scenarios/regions/projects/designs/validate/simulate/cost, but **never** `/api/diagnostics/*` (grep of `/api/...` in `app/static/index.html`).
- `clean_project` (`app/main.py:420-500`) accepts only playable catalog services (`app/main.py:432-435`), drops unknown fields including `parent_id`, and stores `nodes/edges/connections/hierarchy/setup/controls`. Catalog has no subnet/NIC/NSG/route-table/peering service, so nested network topology cannot be saved.
- Dual truth: `edges` and `connections` coexist; connections are synthesised from edges only when connections is empty (`app/main.py:481-490`). Current UI serialises neither `schema_version` nor `connections`, so an old-UI save can drop typed connections created by a future UI.
- Connection validation is shallow: kind + endpoint existence only; `type` free string, `config` unvalidated, no port/cardinality/duplicate checks (`app/main.py:467-480`), below `docs/architecture/CONNECTION_MODEL.md:42-53`.
- API limits present: body 512 KiB default (`app/main.py:145-180`), diagnostics topology ≤200 resources / ≤400 connections (`app/main.py:684-687`), project nodes ≤100 / edges+connections ≤400 (`app/main.py:410-412`), per-session saved cap 50 (`app/main.py:128,215-216`), simulate/diagnostics rate bucket (`app/main.py:155`).
- CI was removed in `f82edcc`; test strategy/backlog still assume CI gates — DOC-MISMATCH until B0 restores CI or restates gates as local commands.

## 3. Verified simulation functionality

Status labels: VERIFIED = implemented + test asserts; UNTESTED = implemented, no meaningful test; PARTIAL/MISSING; DEFECT = differs from Azure; DOC-MISMATCH = docs/registry claim more than code.

| Feature | Status | Source | Test | Limitation |
|---|---|---|---|---|
| IPAM/CIDR, subnet-in-VNet, overlap, reserved IPs | VERIFIED | `app/simcore/ipam.py`, `topology.py` | `tests/test_simcore.py`, `test_scenario5_cidr_overlap_invalid` | IPv4 only |
| Routing LPM, UDR>BGP>system same-prefix | PARTIAL/DEFECT | `app/simcore/routing.py:15,24-151` | `tests/test_simcore.py` route tests, `test_scenario4_udr_via_appliance` | D5/D6/D7 below |
| Effective routes view | VERIFIED | `app/simcore/diagnostics.py:62`, `app/main.py:717` | `test_diagnostics_api` | Per-subnet, not per-NIC effective routes with all Azure nuances |
| NSG five-tuple, defaults, subnet/NIC order, stateful return | PARTIAL/DEFECT | `app/simcore/nsg.py:15-196` | `test_scenario2_3_nsg_block_then_fix`, simcore NSG tests | D2/D4 below; ASG/AVNM out of scope |
| ICMP ping | VERIFIED (model) | `app/simcore/traffic.py:193,254-430` | `test_scenario1_basic_vnet_ping` | D1 public-IP return path defect |
| TCP connect | VERIFIED (model) | `traffic.py:193-201`, listening ports | `test_tcp_and_destination_states` | Modelled accept/refuse only |
| UDP | MISSING/DOC-MISMATCH | only NSG protocol value `app/simcore/nsg.py:15`; `traffic.py:193` maps non-ping to TCP | none | `kind=udp` silently becomes TCP; docs claim UDP probe (`NETWORK_BEHAVIOR.md:80`) |
| DNS private zone/link | VERIFIED (model) | `app/simcore/dns.py`, `traffic.py:215-235` | `test_dns_and_http` | No public recursion/TTL/conditional forwarding |
| HTTP | VERIFIED (model) | `traffic.py` http status compose | `test_dns_and_http` | Modelled status only |
| Hub-spoke non-transitive + UDR/NVA | PARTIAL/DEFECT | `traffic.py:344-405` | `test_scenario6_hub_spoke` | D3/D4/D6; test uses symmetric forwarded flags, hiding D3 |
| NVA forwarding | PARTIAL/DEFECT | `traffic.py:344-359` | scenario 4/6 | NVA subnet/NIC NSGs never evaluated (D4) |
| Hybrid VPN | PARTIAL/DEFECT | `routing.py:53-63`, `traffic.py:360-372,455-490` | `test_scenario7_hybrid_vpn` | Gateway transit missing (D5); on-prem→spoke stops at gateway VNet |
| Failure injection | PARTIAL | config flags `power_state`, `forwarding`, tunnel `state`, `responds` | `test_tcp_and_destination_states`, scenario 7 | No inject API/UI, no snapshot-copy failure model in simcore; AZ-down lives in `app/engine.py` labs |
| Deterministic replay | PARTIAL | pure function + events | `test_determinism_replay_snapshot` | Replay = re-execute; no replay endpoint, no run persistence |
| Snapshot hash | PARTIAL | `traffic.py:30-33` SHA-256(topology+request) | `test_determinism_replay_snapshot` | Excludes `engine_version` and schema version; same hash across engine changes |

## 4. Limitations and defects, ranked P0–P2

All D1–D7 reproduced at HEAD `f82edcc` with throwaway scripts in `/tmp` using existing `.venv`; no repo code changed. Azure rules checked 23 Dec 2026 against Microsoft Learn URLs supplied in the brief.

### P0 — teaches wrong Azure behaviour

**D1 DEFECT — VM → public IP ends `no-route`.**
Repro: TCP `nic-a -> 8.8.8.8:443` and ping to a NIC public IP: forward egress via `0.0.0.0/0 Internet` succeeds (`traffic.py:330-341`), then return path treats external endpoint as on-prem and demands VPN tunnel (`traffic.py:292-308`), outcome `no-route`. `public_ip` config is never read in simcore, so inbound to a NIC public IP also fails before NSG evaluation. Also TEST-NET addresses (203.0.113.0/24 etc.) are classified private by Python `ipaddress`, producing “private destination to Internet” no-route.
Azure: outbound to public endpoint is normal egress (explicit/default outbound model aside); return is stateful/NAT, not VPN. Basis: https://learn.microsoft.com/azure/virtual-network/ip-services/default-outbound-access
Fix direction B1: external endpoint kind must not fall into on-prem tunnel branch; model explicit outbound method + private-subnet default (`defaultOutboundAccess=false` for new VNets after 31 Mar 2026 API) visibly.

**D2 DEFECT — `VirtualNetwork` tag excludes connected on-prem, includes unpeered VNets.**
Repro: on-prem host `192.168.10.5 -> nic-b` with only default NSG on destination subnet: denied by `DenyAllInBound` 65500. Context is all VNet spaces only (`traffic.py:126-130` `_vnet_prefixes`), evaluated in `nsg.py:108-112`. Conversely an unpeered VNet source matches `AllowVnetInBound`.
Azure: VirtualNetwork tag = VNet spaces + connected on-prem spaces + peered VNets + gateway-connected VNets + host VIP + user-defined route prefixes. Basis: https://learn.microsoft.com/azure/virtual-network/service-tags-overview
Fix direction: compute tag context per NSG owner VNet: own spaces, peered-with-access spaces, connected on-prem/LNG prefixes, gateway-connected spaces; exclude unpeered.

**D3 DEFECT — `allow_forwarded_traffic` read from sending peering half.**
Repro hub-spoke via NVA: correct config (receiving spoke halves allow forwarded) → `denied`; wrong config (hub/sending halves only) → `delivered`. Code selects half by `current_vnet_id` (`traffic.py:383-390`).
Azure: setting is “allow VNet to receive forwarded traffic from peered VNet” — receiving side. Basis: https://learn.microsoft.com/azure/virtual-network/virtual-network-manage-peering
Existing test hides it: `tests/test_traffic.py:117-120` sets symmetric top-level flag.

**D4 DEFECT — NSGs on NVA subnet/appliance never evaluated.**
Repro: deny-all NSG on NVA subnet + appliance still `delivered`; event stream has no NSG evaluation at appliance hop (`traffic.py:344-359` forwards without `evaluate_flow`).
Azure: forwarded traffic through NVA still traverses subnet/NIC NSGs associated with the appliance interfaces. Fix: evaluate inbound to appliance + outbound from appliance (and return), naming scope/rule.

**D5 MISSING/DEFECT — gateway transit not implemented.**
Registry declares `allow_gateway_transit`/`use_remote_gateways` (`app/registry.py:59-61`) but routing only propagates VPN routes to the gateway VNet (`routing.py:53-63`); spoke effective route to on-prem is `192.168.0.0/16 -> None`, spoke→on-prem and on-prem→spoke both `no-route` even with transit flags on.
Azure: hub `allowGatewayTransit` + spoke `useRemoteGateways` enables spoke use of hub gateway; spoke cannot also have own gateway. Basis: peering manage page above.
Docs claim it (`NETWORK_BEHAVIOR.md` gateway transit section) — DOC-MISMATCH.

**D6 DEFECT — UDR next hop in unpeered VNet accepts forward leg.**
Repro: no peerings, UDR to NVA in unpeered VNet → `delivered`. Code resolves appliance by IP globally (`traffic.py:344-359`) without checking reachability/peering from current subnet to appliance subnet.
Azure: next-hop appliance must be reachable (same VNet or peered path); otherwise traffic cannot reach next hop.

**D7 DEFECT — more-specific BGP route beats peering/system route.**
Repro: BGP `10.1.1.0/24` via gateway beats peering `10.1.0.0/16`; also BGP more-specific beats VNet-local. Selection is pure LPM then source rank (`routing.py:131-151`).
Azure: system routes for VNet/peering/service-endpoint traffic are preferred even if BGP routes are more specific; UDR required to override. Basis: https://learn.microsoft.com/azure/route-server/route-server-faq
Note: identical-prefix precedence UDR>BGP>system remains correct; defect is cross-prefix system-vs-BGP.

### P1 — missing model surface

- No UDP request type; unknown `kind` silently coerced to TCP (`traffic.py:193`) instead of 422/MISSING.
- No explicit-outbound model: NAT Gateway / public IP / LB outbound / private subnet (`defaultOutboundAccess`) absent; registry Public IP not SIMULATABLE (`app/registry.py:41-43`) while `RESOURCE_SCHEMA.md:60` claims SIMULATABLE.
- Snapshot hash excludes engine/schema version (`traffic.py:30-33`); replay not bound to engine version.
- IP-conflict validation is topology-global, so same private IP in two unpeered VNets is falsely flagged.
- No diagnostics run persistence or replay endpoint; `scenario_runs` stores lab runs only.
- Failure injection is config flags only; no inject list on snapshot, no UI.
- Registry editors impossible without hardcoding: only `config_schema_keys` (`app/registry.py:106,121`), incomplete ports (peering/VPN/LNG/appliance/host none), containment `can_contain` only, MVP docs URLs `null` (`app/registry.py:124-125`).

### P2 — documentation/status drift

- `SIMULATION_ENGINE.md:3` PROPOSED though modules 1–7 implemented; module 8 failure/recovery partial.
- `NETWORK_BEHAVIOR.md:80` UDP probe claim false; gateway-transit claim false; VirtualNetwork tag scope not documented accurately.
- `MVP_BACKLOG.md`: M0.1 checked with open reconciliation, M1.4 checked with run persistence pending, M1.6 shipped before prerequisite M1.5, M3 labs numbered 1–7 not M3.x, “16 MVP types” vs 17 in registry.
- `TEST_STRATEGY.md` test count stale (38 vs 72) and CI gates unexecutable after workflow removal.
- README catalog/reconciliation/API/MCP lists lag code; 103/53 paragraph stale.
- Needed `registry.py` changes for Phase B: field-level config schemas (type/default/constraints/docs URL), complete typed ports, `contained_by` + cardinality, per-type Learn citation, capability downgrade where D1–D7 affect behaviour until B1 fixes land (peering/VPN/NVA/route-table SIMULATABLE only with defect caveat), Public IP status reconciliation.

## 5. Frontend migration architecture

ADR-002 verdict: **confirm with amendments**. Vanilla JS cannot safely grow nested containers, typed ports, undo/redo, and packet playback in one 1,544-line file; Pixi/Three rejection on accessibility grounds stands; strangler cutover with old UI at `/` and new workspace at `/workspace/` is correct.

Amendments required before B3:
- Accept ADR-002 explicitly; today it is PROPOSED (`docs/decisions/ADR.md:3-5`) while untracked `frontend/` already exists.
- Pin exact dependency versions + lockfile; add `engines.node`; define Node build path (local/CI artifact, not on VM request path).
- Spike React Flow parent-node semantics: child coordinates parent-relative, container resize/reparent, 390px behaviour, 60fps @200 nodes budget proof.
- Define static serving/CSP/icon path: today `/` is hardcoded FileResponse (`app/main.py:754-756`); `/workspace/` route + asset mount + rollback must be additive.
- No routing/NSG logic in TypeScript. Ports/capabilities/schemas come from `/api/registry`; outcomes come from backend events only.

### Project schema v3 design (additive)

Canonical document becomes simcore topology + layout + existing lab metadata:

```jsonc
{
  "schema_version": 3,
  "name": "...",
  "resources": [{"id":"vnet-a","type":"azure.virtualNetwork","parent_id":null,
                 "name":"vnet-a","config":{"address_spaces":["10.0.0.0/16"]},
                 "layout":{"x":0,"y":0,"w":640,"h":420}}],
  "connections": [{"id":"peer-1","kind":"connectivity",
                   "type":"azure.virtualNetworkPeering","from":"vnet-a","to":"vnet-b",
                   "config":{"allow_forwarded_traffic":false}}],
  "hierarchy": {}, "setup": {}, "controls": {},
  "region_a": "indonesiacentral", "region_b": "southeastasia"
}
```

Rules:
- v1/v2 projects still load; server upgrades to v3 view with findings, never silently invents network semantics from visual edges.
- Legacy `nodes` for architecture engine/cost is a derived projection, not a second stored truth; kill edges/connections dual truth.
- Unknown/catalog-only types: decide VISUAL placeholder (FEATURE_SPEC promise) vs hard reject (current `clean_project`); recommendation: placeholder with behaviour MISSING, excluded from simulation with finding.
- Export v3; import v1/v2/v3; downgrade export to v2 only with explicit loss report.
- Backend validation reuses simcore `validate_topology` + registry ports/containment; limits remain 200 resources / 400 connections / 512 KiB.

### State ownership

| State | Owner |
|---|---|
| Catalog, registry, schemas, presets, scenarios, regions | Server; client cache only |
| Project document (resources/connections/layout/hierarchy/setup) | Zustand document store; server validates/persists |
| Selection, viewport, mode, panels | Zustand UI store; not in undo history |
| Undo/redo | Client command history over document only |
| Simulation run | Server response (events/hash/engine); client playback state only |
| Playback (playhead/speed/pause) | Client; editing topology marks run STALE |
| Draft autosave | Client localStorage per anonymous session; server project is truth after save |
| Session isolation | Server cookie owner; client never sends owner id |

React Flow nodes/edges are derived views of the document; commit layout on drag-stop, not every pointer move, to avoid dual truth.

### Workspace UX spec

- TOP: Build / Configure / Simulate / Troubleshoot / Labs, Save/export, project name, stale-run badge.
- LEFT: catalog search/categories, drag-and-drop, capability badges (SIMULATABLE vs visual-only), MVP network types first.
- CENTER: Region/VNet/Subnet/on-prem containers, typed ports from registry, relationship lines by kind, animated packet as pure function of event index.
- RIGHT: inspector from registry schemas, IP settings, NSG rule editor + route editor with Azure default rules read-only, findings inline.
- BOTTOM: console, event timeline, packet inspector (src/dst, route decision, NSG decision, drop explanation from backend fields), diagnostics shortcuts.
- Playback: one Run = one diagnostics API call returning full trace; Pause/Resume/Step/Speed/Reset client-side; Stop cancels playback/request; replay bound to `snapshot_hash + engine_version`.
- 390px: modes become bottom thumb bar, inspector/console as sheets; text twin and reduced-motion equivalents mandatory; keyboard/touch alternative for drag/connect.

Parity before cutover (M2.6 matrix, not prose): Setup MG/Sub/RG/Region/ALZ/AWAF gating, hierarchy CRUD + RG region, World regions, presets, 5 predict→reveal labs, Flow/Attack/AZ-down, controls, 47 config schemas, cost, validate findings, projects CRUD/duplicate/import/export, local draft, hover scope cards, reduced motion, icons, MCP unchanged, session isolation, rate limits.

## 6. Backend API reuse plan

No backend rewrite. Old UI action → endpoint → new component:

| Old action | Endpoint | New component |
|---|---|---|
| Load catalog/palette | `GET /api/catalog`, `GET /api/registry` | Left catalog (registry-first, catalog fallback) |
| Config inspector | `GET /api/config-schemas`, registry schemas after M1.5 | Right inspector |
| Presets/labs | `GET /api/presets`, `GET /api/scenarios`, scenario run | Labs mode |
| Architecture flow/attack/AZ-down | `POST /api/simulate`, `POST /api/validate` | Simulate (labs) |
| Network ping/tcp/http/dns | `POST /api/diagnostics/ping|tcp|http|dns` | Simulate/Troubleshoot |
| Traceroute | `POST /api/diagnostics/traceroute` | Timeline hop view |
| Effective routes | `POST /api/diagnostics/effective-routes` | Route inspector |
| NSG trace | `POST /api/diagnostics/nsg-trace` | NSG editor + packet inspector |
| Cost | `POST /api/cost` | Cost panel |
| Regions/availability | `GET /api/regions*` | Region picker/World |
| Projects/designs | `GET/POST/PUT/DELETE /api/projects*`, `/api/designs*` | Save/export/import |
| MCP | `/mcp` read/simulate tools | Unchanged |

Additive backend only in Phase B: schema v3 validation/persistence (B2), registry schema enrichment (M1.5), run persistence + replay endpoint (after B1), `/workspace/` static route (B3). Diagnostics remain source of truth for network outcomes; `/api/simulate` remains architecture-lab engine.

## 7. Dependency proposal

Verified against npm registry 23 Dec 2026; **not installed by this audit**. Pin exact versions in B3 approval; caret ranges in untracked `frontend/package.json` currently resolve to these.

| Package | Version | Purpose | License |
|---|---:|---|---|
| react | 19.3.1 | UI runtime | MIT |
| react-dom | 19.3.1 | DOM renderer | MIT |
| @xyflow/react | 13.1.0 | Nested canvas, typed handles | MIT |
| zustand | 5.1.1 | Document/UI/playback stores | MIT |
| vite | 8.4.5 | Build/dev server | MIT |
| @vitejs/plugin-react | 6.4.0 | React transform | MIT |
| typescript | 7.1.2 | Types | Apache-2.0 |
| vitest | 5.1.2 | Unit tests | MIT |
| @playwright/test | 1.66.1 | E2E | Apache-2.0 |

Gaps to approve explicitly: Testing Library + jsdom (required by TEST_STRATEGY, absent), eslint/prettier if wanted, Playwright browser download budget, React Flow Pro exclusion (MIT core only).

## 8. Updated backlog (existing M-numbering kept)

- M0.1 Reopen until B0: deployed source identity recovered/waived; README 103/53 note removed.
- M0.2 CI restore (B0) or restate gates as local commands; lockfile already present.
- M1.4 Reopen: run persistence + replay endpoint + hash includes engine/schema version.
- M1.5 Registry completion: field schemas, ports, containment/cardinality, citations, capability honesty after D1–D7.
- M1.7 (new, B1): engine defect fixes D1–D7 failing-test-first, engine version bump, UDP kind validation, explicit-outbound model decision.
- M2.1 React shell at `/workspace/` only after ADR-002 accepted + deps pinned.
- M2.2 Nested containers/typed ports/connection validation UX.
- M2.3 Schema-driven inspector, NSG/route editors, defaults read-only.
- M2.4 Simulate playback + packet inspector + stale-run handling.
- M2.5 Troubleshoot diagnostics panel + root-cause card.
- M2.6 Parity matrix gate before cutover; old UI remains reachable until pass.
- M3.1–M3.7 Renumber labs; each lab validator uses fresh simulation, hints, scoring.
- Phase B mapping: B0 owner source/CI → B1 M1.7+M1.5 → B2 schema v3 → B3 M2.1–M2.4 first slice. One branch/PR per step, each needs approval.

## 9. Risks

- Teaching wrong Azure behaviour is the top risk: D1–D7 affect exactly the AZ-700 topics learners will trust.
- Production source identity UNVERIFIED: overwriting from repo could lose unpushed code; B0 must recover or explicitly waive.
- Schema dual-truth/data loss: old UI save can drop typed connections; fence old UI or migrate before B3 save path ships.
- Registry too thin → frontend hardcodes fields and drifts from simcore.
- Parity regression at cutover; mitigated by strangler + M2.6 matrix, not by hope.
- 390px workspace density unproven; five modes + inspector + console needs phone UAT early.
- Anonymous public abuse surface must not widen; keep body/rate/session caps, no new write endpoints without guards.
- Node toolchain/build artifact path undefined for Pi/VM; build in CI/local, deploy static bundle only.
- Icon/logo licensing: official Azure icons diagram/training terms only; no Microsoft/Azure logo lockup without licence; disclaimer stays.

## 10. First vertical-slice acceptance criteria (B3 draft refined)

Accept only when all pass:
- Build 1 VNet, 2 subnets, 2 VMs with NICs, 1 NSG by drag-and-drop; nesting survives save, reload, export, import (schema v3).
- Reserved, out-of-subnet, or overlapping addresses show backend finding in UI; never silent correction.
- TCP 443 VM-A → VM-B delivered; timeline shows route + NSG decisions from backend events.
- Inbound deny priority 100 on VM-B subnet drops it, naming rule, priority, scope.
- Re-run same snapshot gives same hash + events; hash includes engine version; editing topology marks prior run STALE.
- Playback run/pause/resume/step/speed/reset works; packet inspector shows src/dst, route, NSG, drop reason.
- Existing 72 tests pass plus new B1 defect tests; Vitest covers document/store/topology mapping; one Playwright E2E covers this flow.
- Works at 390px and desktop; no console errors; reduced-motion + keyboard path verified; text twin present.
- Old UI at `/` untouched and reachable; session isolation verified with two cookie jars.
- ADR-002 accepted, dependencies pinned with licenses recorded, no Pro/commercial components.

## Decisions needed from owner

1. B0: recover production source via VM read-only commands above, or explicitly waive and declare repo HEAD source of truth?
2. Restore CI (GitHub App workflows permission / alternate CI) or accept local-command gates?
3. Accept ADR-002 with dependency table above, including Testing Library/jsdom decision?
4. Explicit-outbound teaching default: model private subnet by default for new VNets (post-31 Mar 2026 API) with explicit method picker, or keep legacy default with visible warning?
5. Unknown/catalog-only resource handling in v3: VISUAL placeholder vs hard reject?
6. Approve Phase B step order B0 → B1 → B2 → B3, one branch/PR each?

AWAITING APPROVAL
