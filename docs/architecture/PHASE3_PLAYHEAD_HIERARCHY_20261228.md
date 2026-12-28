# Phase 3 — UX canvas playhead/node sync + hierarchy highlight (28 Dec 2026)

Scope: simulation playback playhead syncs the highlighted node/hop in
canvas + timeline (pause/step/speed already existed), hierarchy
breadcrumb/selection highlight (management group / subscription /
resource group / region + canvas containment) clear on phone,
keyboard/accessibility preserved, no new components or restyle beyond
need, English UI. No simcore/catalog change (125 catalog, 47 playable,
simcore-0.9.0 unchanged).

## What changed

- `frontend/src/playhead.ts` (new, pure): `directHopIds` (event
  from/to on canvas), `activeHopIds` (direct + containment ancestors,
  plus the NSG/route table a hop evaluated), `containmentChain`
  (cycle-safe), `hierarchySegments` (MG -> subscription -> RG ->
  region -> selected containment, last = current), `hopLabel`
  ("Hop 3 of 9: nsg-evaluation — vm-web → sn-app").
- Canvas: direct hop nodes keep the strong orange highlight;
  containment ancestors / evaluated associations get a softer dashed
  context ring, including VNet/subnet group container borders (wrapper
  class, previously only the group label changed colour). Selection
  ring is blue and distinct from the hop highlight.
- Breadcrumb above the canvas (all modes): labelled segments
  (Management group / Subscription / Resource group / Region /
  Virtual network / Subnet / …), current segment marked
  `aria-current`, wraps on 390px with no horizontal overflow.
- Timeline hops are real buttons with `aria-current="step"` on the
  playhead hop; Arrow/Home/End keys move the playhead; the current
  hop scrolls into view while playing/stepping; a polite live region
  announces "Hop X of Y: …". At the last hop Step disables and the
  playback button becomes Replay (restarts from hop 1).
- Setup panel: the hierarchy crumb is now the same labelled segment
  list (region = the selected RG's region), and the hierarchy
  explorer highlights the setup-selected MG/subscription/RG chain.

## Evidence

- Vitest 158 passed (151 + 7 new `playhead.test.ts`), build pass
  (Pi canonical clone).
- Playwright `phase3-playhead.spec.ts` 2/2: desktop run/pause/step/
  timeline click/keyboard arrows+End/Replay/speed, breadcrumb follows
  selection, axe zero critical/serious; phone 390px breadcrumb wraps,
  overflow 0 before/after run. Regression: basic-vnet (2) +
  r1-journey incl. axe (2) + keyboard-delete (1) = 5/5.
- pytest 311 passed (unchanged backend; scratch run needed a local
  frontend build for the dist-serving test).
