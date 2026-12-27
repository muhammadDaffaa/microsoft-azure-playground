# Phase 8 — Advanced Capabilities (24 Dec 2026)

Status: PASS WITH LIMITATIONS. Auto-approved by Alex through last phase.
Prioritised by user value / feasibility / dependency; speculative
features not implemented automatically.

## Shipped this phase
- **Terraform export** (Export ▾ → Export Terraform): deterministic
  azurerm HCL for VNet, subnet (+ NSG/route-table associations), NSG
  rules, route tables, VNet peering (reverse-peering note). VM and
  unmapped kinds are TODO/unmapped comments — never invented values.
  Resource group + location are variables supplied by the user.
- **Project version history**: every project update snapshots the
  previous version (`project_revisions`, owner-scoped, cap 20/project);
  `GET /api/projects/{id}/revisions`,
  `POST /api/projects/{id}/revisions/{rid}/restore` (restore snapshots
  current first, so restore is itself undoable); delete cleans revisions.

## Already present (Module I)
Cost estimation, Bicep/PNG/Markdown/JSON export, snapshot import,
multi-region, hybrid labs, MCP read/simulate.

## Explicitly not implemented (PARK, needs separate approval)
Azure Policy evaluation engine, live ARM/OAuth, collaboration,
WAF assessment scoring, DR simulation, catalog breadth expansion
(frozen until registry v2 consumers land), Bahasa toggle (D4).

## Evidence
- pytest 167 PASS (166 + 1 new `test_phase8_advanced.py`: snapshot,
  list, cross-session 404, restore, restore-undoable).
- Vitest 74 PASS (73 + 1 terraform export), frontend build PASS.

## Known limitations
- Revision history has API only; no UI panel yet.
- Terraform export is design topology, not a validated plan; no
  `terraform validate` run (no provider download in this environment).
