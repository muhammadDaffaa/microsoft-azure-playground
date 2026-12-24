# Azure Playground — Phase 2 Foundation & Data Model (24 Dec 2026)

Status: implemented locally, NOT deployed (deploy needs separate approval;
footer/GitHub HEAD batching rule from Phase 1 sec. 13).

## Shipped slices
1. Docs reconciliation: Phase 1 doc canonical (approved 23:05 WIB);
   technical-debt register reconciled item-by-item.
2. Registry v2 (`app/registry.py`): every type carries arm_type (null =
   MISSING, only NSG verified in-repo), parent_scope, relationships,
   containment, config_schema, validation_rules, simulation module,
   pricing status MISSING, deployment status, copy.purpose, docs.
   Catalog breadth frozen (93 + 22 MVP = 115 types).
3. Governance model (`app/governance.py`, pure): tenant root
   non-deployable, scope chain MG -> subscription -> RG, RBAC and Policy
   assignments as separate inherited chains. Semantics verified
   24 Dec 2026 on Microsoft Learn (management groups module; URL in
   module docstring + governance.docs). Policy evaluation NOT built.
4. Schema v4 opt-in: governance + typed relationships
   (containment/association/connectivity/dependency/visual), validated,
   duplicate-preserving; v3 stays frontend current; lossless
   upgrade_v3_to_v4 with round-trip test; unknown version = 422.
5. Decision vocabulary at result boundary: network_decision
   NETWORK_ALLOWED/DENIED/INDETERMINATE/UNSUPPORTED_SCENARIO +
   application_outcome separate; engine outcomes unchanged (replay-safe).
6. Findings contract helper: code/severity/msg/resource_id/fix.

## Not done (honest)
- Full `api/` route split of main.py (governance extraction is slice 1).
- Frontend generation of copy/pricing from registry v2.
- Managed Disk first-class model (Phase 4), undo/redo (Phase 3).
- Deploy: production still R1 build f32251b until Alex approves.

## Evidence
tests/test_phase2_foundation.py (registry v2, governance chains,
v4 save/reload/duplicate/reject, lossless upgrade, vocabulary) +
full pytest/Vitest/build gate recorded in commit message.
