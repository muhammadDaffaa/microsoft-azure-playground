# Azure Playground — Phase 3 Visual Designer (24 Dec 2026)

Status: implemented locally, NOT deployed (deploy needs separate approval;
footer/GitHub HEAD batching rule from Phase 1 sec. 13).

## Shipped
1. General undo/redo (`frontend/src/store.ts`): document snapshots
   (resources + hierarchy/region meta + project name), cap 50, same-key
   edits within 1s coalesce (typing = one step), new edit clears redo,
   open/import/new clears history. Header ↩ Undo / ↪ Redo with disabled
   reasons + Ctrl/Cmd+Z, Ctrl+Shift+Z / Ctrl+Y (ignored while typing in
   form fields). Replaces the delete-only undo banner.
2. Multi-select: Shift/Ctrl/Cmd-click (box selection tried and removed: React Flow
   onSelectionChange looped against controlled nodes — maximum update depth);
   primary selection = last picked; inspector shows count + list +
   Delete selected (descendants included, one undo step) + Clear.
3. Typed edges (`frontend/src/edges.ts`): association (dashed, NSG link)
   vs connectivity-overlay (orange, test path only, not a cable);
   containment stays nesting. Plain-language line legend in Build mode.
4. Hierarchy explorer (`ParityPanel`): nested Tenant Root Group ->
   management group -> subscription -> resource group tree with rename
   + RG region inline; labelled governance grouping, not a cable.
   Existing setup chain, canvas grouping, config panels, save/load
   unchanged (verified in Phase 0).

## Not done (honest)
- Full `api/` route split of main.py — still deferred; governance
  extraction (Phase 2) remains slice 1. No user value in Phase 3 scope,
  refactor risk without behaviour change.
- Group move of multi-selected nodes (drag moves one node; selection
  bulk delete only). VM/NIC/disk config depth is Phase 4.
- Deploy: production still R1 build f32251b until Alex approves.

## Evidence
frontend/src/store.test.ts (undo/redo/multi-select), edges.test.ts
(typed edges), e2e/phase3-designer.spec.ts + full pytest/Vitest/build/
Playwright gate recorded in commit message.
