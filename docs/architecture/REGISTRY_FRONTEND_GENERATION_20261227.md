# Registry-generated frontend module (M2, 27 Dec 2026)

Status: implemented; backend registry v2 is the single source for the
frontend copy/pricing/config slices below. Partial by design — the
remaining-drift list at the end is the honest remainder, not a claim of
full generation.

## What moved

- **Backend single source** (`app/registry.py`): palette copy
  (`copy.purpose` from `catalog.json`, `copy.analogy` for the 47 playable
  services + 7 canvas types (incl. Managed Disk, M3), `copy.palette_label`), pricing baseline
  mapping (`pricing` from `app/pricing.py`: 32 `baseline`, 15
  `usage-only` with reason, everything else `MISSING`), and
  inspector-rendered MVP config fields (`config_schema` label/type/
  options/default for VM/NIC/route-table/peering; key-only keys stay
  key-only). `arm_type` is still only set where verified in-repo
  (NSG); nothing was invented to fill the projection.
- **Generator** (`scripts/generate_frontend_registry.py`, `--check` for
  CI/manual): renders the checked-in `frontend/src/registry.generated.ts`
  from `build_registry()`. Consumer projection only — playable copy,
  seven canvas types' copy, config fields/defaults, pricing mapping.
  Capabilities/ports/containment/`arm_type` and catalog-only copy stay
  backend/API-served (no frontend consumer; projecting them would only
  bloat the entry bundle).
- **Drift gate** (`tests/test_registry_frontend_drift.py`): re-renders
  from the live registry and byte-compares with the checked-in file, so
  a registry change without regenerating fails pytest (and therefore
  CI). Regenerate: `python3 scripts/generate_frontend_registry.py`.
- **Consumers migrated** (duplicated hand tables removed):
  - Palette copy/purpose/analogy: `App.tsx` Build palette + catalog list
    + inspector analogy now read generated copy via the adapter
    `frontend/src/registry.ts`; `frontend/src/catalogCopy.ts` (47 + 6
    hand analogies) deleted, its test replaced by `registry.test.ts`.
  - Config schemas/defaults: inspector VM/NIC selects (OS, size, power
    state, OS disk type/size, private-IP allocation), route-table
    propagate toggle and the four peering toggles render label/options/
    default from generated `CONFIG_FIELDS`. Catalog config schemas
    (47 playable) are pinned in the generated file
    (`CATALOG_CONFIG_SCHEMAS`, drift-tested, tree-shaken from the app
    bundle — no bundle consumer yet).
  - Pricing baseline mapping: `parity.ts` `costNodes` no longer carries
    its own service table; it asks the adapter, which sends a kind's
    catalog service only when the generated pricing status is
    `baseline`/`usage-only` (backend still prices or reports MISSING).
    Full baseline mapping is pinned in `PRICING_BASELINES`
    (drift-tested, tree-shaken; the cost path stays server-side).

## Remaining drift (not migrated, deliberate)

- Canvas kind ↔ registry type / catalog service adapters
  (`registry.ts` `KIND_COPY_TYPE`/`KIND_COST_SERVICE`,
  `topology.ts` `TYPE`/`KIND`): canvas kinds are a frontend-only
  concept; the backend registry has no kind concept to generate from.
  Note `vm` copy/config map to `azure.virtualMachine` while its
  topology type is `azure.networkInterface`.
- Catalog list itself (name/category/depth) is still fetched from
  `/api/catalog`; only purpose/analogy come from generated copy (API
  purpose kept as fallback). Catalog config schemas are still served by
  `/api/config-schemas`; the generated copy is a drift pin, not a
  runtime consumer.
- Icons: `icons.ts` `ICON_SLUGS`/`KIND_ICONS` (synced to the icon
  manifest by `icons.test.ts`, not the registry) and product names.
- Export kind labels / ARM types: `markdownExport.ts` `KIND_LABEL`,
  Bicep/Terraform resource type strings (registry `arm_type` remains
  MISSING except NSG — exports keep their own verified strings).
- Inspector/lab hand copy and option lists outside the migrated fields:
  NSG default-rules list, rule direction/access options, route next-hop
  options, `labs.ts` `CONTROL_LABELS`, edge legend, validation messages.
- Hierarchy/setup defaults (`parity.ts` mirrors `app/main.py`
  `DEFAULT_HIERARCHY`), default lab topology/CIDRs/IPs (`topology.ts`,
  `store.ts` add defaults), region defaults.
- VM size option order now follows the catalog schema order
  (`Standard_D2s_v5` first); the old inspector hand order differed —
  same option set and default, order only.
