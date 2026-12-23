# Azure Playground — React workspace (first vertical slice, B3)

React + TypeScript + Vite + React Flow + Zustand, served under `/workspace/`
(Vite `base: '/workspace/'`). Backend untouched by this slice; deployment
routing of `/workspace/` to this bundle is a separate step.

Slice: Basic VNet connectivity lab — left catalog (search + categories;
MVP network resources addable by click/drag, catalog-only services are
visual references), center nested VNet > Subnet containers with VM/NIC and
NSG nodes, typed handles (traffic in/out, subnet→NSG association), right
inspector (name, address space, prefix, private IP, NSG association, NSG
custom-rules editor with read-only Azure default-rules note), top modes
(Build/Configure/Simulate/Troubleshoot/Labs) + Save/Export/Import, bottom
simulation console.

Simulation is server-computed only (`POST /api/diagnostics/ping` and
`/api/diagnostics/tcp` with `destination_port: 443`); no routing/NSG logic
in TypeScript. Playback (Pause/Resume/Step/Speed/Reset) is client-side over
returned events; timeline + packet inspector render backend route/NSG
decisions and drop explanations, with `engine_version` + `snapshot_hash`.
Editing the topology after a run marks the result **STALE** (layout moves
and renames do not).

Default lab: 1 VNet `10.0.0.0/16`, subnets `sn-web`/`sn-app`, VMs
`vm-web`/`vm-app`, NSG `nsg-app` (no custom rules) associated to `sn-app`
via subnet config `nsg_id`. Add the inbound deny rule (priority 100) in the
inspector and re-run to see the denied outcome naming the rule.

Save posts the schema_version 3 document `{name, schema_version: 3,
topology, layout}` where `layout` is `{resource_id: {x, y, name?,
parentId?}}`; save errors are surfaced in the inspector, never swallowed.
Export downloads the same document as JSON; Import accepts it (or a bare
simcore topology).

## Run locally

```bash
# backend (repo root; PUBLIC_SESSIONS=1 enables per-session isolation)
PUBLIC_SESSIONS=1 DATA_DIR=/tmp/pg-data uvicorn app.main:app --port 8000
# frontend
npm install && npm run dev   # http://127.0.0.1:5173/workspace/, /api proxied to :8000
npm test                     # Vitest (topology conversion, NSG, stale, import)
npm run build                # typecheck + production bundle in dist/
npm run e2e                  # Playwright (needs backend above + chromium)
```

State: Zustand single store (`src/store.ts`) — resources, selection, mode,
simulation playhead, run fingerprint for stale detection. Split into
topology/selection/simulation/session stores when the workspace grows past
this slice.

Known limitations: modes other than Labs are navigation emphasis only (all
panels stay available); catalog-only services cannot be added (behaviour
MISSING); drag-add drops into the default parent rather than the exact
container under the cursor; no project open/list UI yet (Save + Export/
Import only).
