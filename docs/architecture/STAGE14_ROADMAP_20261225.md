# Stage 14 — Next Development Roadmap (25 Dec 2026)

Roadmap only. Nothing implemented this stage. Basis: Stage 9 phase
matrix, Stage 10 TEST 1–10 PASS, Stage 11 accuracy probes, Stage 12 UX/
architecture review, Stage 13 verdict **CONDITIONAL GO public beta /
NO-GO finished-product promotion**. Repo HEAD at writing `243d961`;
production footer `b30ee69`; GitHub HEAD `f32251b` (push pending Alex
approval). Catalog counted from source: 93 services, 47 playable,
46 catalog-only; 11 labs; engine `simcore-0.6.0`.

Priority key: **P0** critical defect / release condition · **P1** core
functionality · **P2** simulation & quality enhancements · **P3**
advanced capabilities (explicit approval gate each).

## Current health (one paragraph)

Core is verified, not claimed: pytest 168 + Vitest 74 + Playwright
10/10 (Stage 10/13 fresh runs), simulation accurate for its declared
network-layer scope vs Microsoft Learn (Stage 11), no BROKEN phase,
no critical defect found. The product is held back by trust/ops gaps,
not engine gaps: client draft loss, no CI gate, GitHub behind
production, no user evidence (G2), VM ops facts MISSING. Roadmap order
below follows that: fix trust first, then core completeness, then
simulation depth, then breadth.

## P0 — Critical / release conditions (Milestone M1 "Trust tranche")

### P0-1 Draft autosave + restore + beforeunload guard
- Value: prevents silent loss of unsaved work on refresh/close — the
  only data-loss defect found (Stage 12 grep-verified, Stage 13
  re-verified: localStorage holds only welcome flag + lab completion).
- Justification: Saved ✓/Unsaved indicator exists but protects
  nothing; a beginner losing a first topology will not return.
- Dependencies: none (frontend only, no backend).
- Complexity: S.
- Risks: restoring a stale draft over a newer server project —
  mitigate with timestamp + explicit restore prompt, never silent.
- Acceptance: edit → refresh → restore prompt → topology identical;
  saved project never overwritten without prompt; Vitest + Playwright
  journey cover refresh-restore; beforeunload fires only when unsaved.

### P0-2 React error boundary + catalog/account failure states
- Value: render crash currently = blank page (proved Phase 3);
  catalog fetch failure = silently empty palette.
- Justification: public beta users hit failures we cannot see; a
  recoverable error with draft-export escape hatch keeps trust.
- Dependencies: P0-1 (escape hatch exports the autosaved draft).
- Complexity: S.
- Risks: boundary masking real bugs — log error to console + show
  build hash in the fallback so reports are actionable.
- Acceptance: forced render throw shows fallback + reload + export
  draft, not blank; catalog fetch failure shows retry state; e2e
  covers both.

### P0-3 GitHub push (Phase 2–8 + Stages 10–14) + CI gate + close PR #1
- Value: regression becomes enforced, not manual; GitHub HEAD equals
  production footer again (R1 gate G6 criterion).
- Justification: Stage 13 regression = ADEQUATE but manual; one
  forgotten local run ships a regression to public beta.
- Dependencies: **Alex** — approve snapshot push (previous approval
  expired 24 Dec 2026), grant GitHub App `workflows` permission or
  add workflow via GitHub UI, close PR #1 manually.
- Complexity: S (process, not code).
- Risks: push changes GitHub HEAD ≠ footer until next deploy —
  sequence push → redeploy same commit → verify footer = HEAD.
- Acceptance: GitHub HEAD = production footer; CI runs pytest +
  Vitest + build on push and is green; PR #1 closed.

### P0-4 D1 product promise + G2 two non-IT testers (owner Alex)
- Value: release claim needs user evidence, not expert review
  (Stage 12 priorities are unvalidated by users).
- Justification: D1 due 27 Dec 2026 (`docs/RELEASE_R1_CHECKLIST.md`);
  G2 is the only open R1 gate — 2 non-IT testers explain why a packet
  was blocked.
- Dependencies: Alex recruits testers; P0-1/P0-2 first so testers do
  not hit known data-loss/blank-page defects.
- Complexity: S (coordination).
- Risks: testers fail comprehension → roadmap reorders toward Learn
  mode copy before any P2/P3 work. That is the point of the gate.
- Acceptance: D1 promise recorded in checklist; EV-02 notes from 2
  testers; verdict keep-public / private-only / pause recorded.

### P0-5 VM ops facts: size, cost, budget alert, auto-shutdown
- Value: public beta runs on one VM + SQLite (single point of
  failure); cost/budget unknown = surprise bill or silent downtime.
- Justification: MISSING since 23 Dec 2026; Stage 13 ops = PARTIAL.
- Dependencies: **Alex** supplies/verifies from Azure portal; no
  credential sharing needed.
- Complexity: S.
- Risks: none technical; decision risk only (keep public vs pause).
- Acceptance: size/region/monthly cost/budget alert/auto-shutdown
  recorded in checklist + office row 31; numbers sourced, not estimated.

## P1 — Core functionality (Milestone M2 "Core completeness")

### P1-1 Registry-generated frontend copy/config/pricing
- Value: kills the 4-source drift (catalog copy, pricing mapping,
  config schemas, registry) — the extensibility blocker from Stage 9.
- Justification: catalog breadth is frozen (Phase 1 rule) until this
  lands; every P3 resource depends on it.
- Dependencies: registry v2 (done Phase 2); build-time generation.
- Complexity: M.
- Risks: generated copy losing plain-language quality — keep copy
  fields in registry, generate structure only; snapshot test diff.
- Acceptance: adding a playable type touches registry only; frontend
  copy/config/pricing generated; drift test fails CI on mismatch;
  existing 47 playable render identical (screenshot diff).

### P1-2 Save conflict check (expected revision → 409)
- Value: two tabs editing one project currently last-write-wins
  silently (Stage 12).
- Justification: revisions API already exists (Phase 8); only the
  check + UI warning are missing.
- Dependencies: none.
- Complexity: M.
- Risks: false conflicts from autosave (P0-1) — draft is local-only,
  conflict check applies to explicit save only.
- Acceptance: stale-tab save returns 409 with "changed elsewhere —
  reload or save as new"; both paths tested e2e.

### P1-3 Validation summary panel (click → resource)
- Value: config errors currently hide under inspector fields; a
  "N problems" list makes troubleshooting teachable.
- Justification: backend findings already exist (`validate_topology`);
  this is presentation, not new logic.
- Dependencies: none.
- Complexity: M.
- Risks: jargon leaking into UI — findings mapped to plain language,
  internal codes stay in Advanced (R1 rule).
- Acceptance: topology with 3 seeded errors shows 3 plain-language
  items; click selects + scrolls to resource; fixing clears live.

### P1-4 Keyboard delete + group-move; revisions UI panel; lazy-load
- Value: daily canvas speed (Delete unbound — Stage 12 verified);
  revisions API has no UI; 594 KB single chunk is phone-heavy.
- Justification: three small, independent, high-frequency wins.
- Dependencies: none; lazy-load exporters/labs via dynamic import.
- Complexity: S each.
- Risks: keyboard delete vs form typing — ignore when focus is in
  input/textarea (same guard as undo shortcuts).
- Acceptance: Delete removes selection (1 undo step); multi-select
  drag moves group; revisions list/restore usable in UI; initial
  chunk measurably smaller, build + e2e green.

### P1-5 Shell slice extraction (App.tsx / main.py / labs.py)
- Value: 1,249 / 1,423 / 1,534-line shells are the confirmed debt;
  pure modules are healthy.
- Justification: Phase 1 Option B — incremental, behaviour-preserving,
  one slice per commit with full test gate. Do it as P1 items touch
  those files, not as a big-bang refactor.
- Dependencies: P0-3 CI gate first, so extraction is protected.
- Complexity: M–L incremental.
- Risks: regression during extraction — mitigated by CI + e2e.
- Acceptance: inspector editors extracted per kind; no behaviour
  change (suite + e2e unchanged green); line counts trending down.

## P2 — Simulation & quality enhancements (Milestone M3 "Accuracy depth")

### P2-1 Augmented NSG address lists + `Any` normalisation
- Value: real Azure rules use multi-prefix rules; today they are
  rejected invalid (Stage 11 probe). Importing real rules needs it.
- Justification: highest-value accuracy gap; ports already support
  lists/ranges, addresses do not.
- Dependencies: none (simcore + validation + inspector).
- Complexity: M.
- Risks: rule-matching regressions — extend Phase 5 acceptance set
  first, then implement.
- Acceptance: multi-prefix rule matches each prefix, non-matching
  prefix falls through; `Any` imports as `*`; deciding rule named.

### P2-2 Service-tag registry (modelled prefixes only)
- Value: only VirtualNetwork/Internet/AzureLoadBalancer modelled;
  e.g. `Storage` is rejected today.
- Justification: service tags are core AZ-700 material; honest
  modelling beats rejection for learning.
- Dependencies: Microsoft Learn verification per tag (prefixes are
  Azure-published ranges — model only what docs state, label the
  rest MISSING, never invent ranges).
- Complexity: M.
- Risks: tag prefix ranges change in Azure — record docs URL +
  checked_at per tag in registry (P1-1 pattern).
- Acceptance: each added tag has docs source + checked date + probe
  test; unmodelled tags still fail closed with plain-language reason.

### P2-3 Managed Disk as resource + data disks
- Value: disk is currently a VM field; data disk MISSING (Phase 4).
- Justification: completes VM configuration story; `disk-storage`
  is catalog-only today — first breadth item after P1-1 unfreezes.
- Dependencies: P1-1 (registry-generated config).
- Complexity: M.
- Risks: schema change — additive config only, v3 projects load
  unchanged (round-trip test).
- Acceptance: attach/detach data disk in inspector, persists,
  exports Bicep/Terraform or honest TODO; old projects unaffected.

### P2-4 VPN gateway / NVA canvas kinds; directional peering flags
- Value: hybrid labs exist but gateway/NVA are lab-only constructs;
  peering access/forwarded flags are flat both-directions today.
- Justification: hub-spoke/hybrid is the AZ-700 centre of gravity.
- Dependencies: P1-1; simcore already evaluates gateway transit
  halves (D5) and forwarded traffic (D3).
- Complexity: M–L.
- Risks: canvas kind = edits in store/App/topology/edges/copy —
  P1-5 extraction first reduces this.
- Acceptance: build hub-spoke with canvas gateway + NVA next-hop,
  simulate spoke→spoke via UDR; peering flags settable per direction;
  Bicep emits both peering directions.

### P2-5 Service-endpoint route precedence; Terraform validate evidence
- Value: service-endpoint routes cannot be overridden by UDR in
  Azure — not modelled; Terraform export never validated by
  `terraform validate`.
- Justification: correctness of exported IaC claim; routing accuracy.
- Dependencies: P2-2 (tags/endpoints overlap); terraform binary in
  CI or documented manual evidence.
- Complexity: M / S.
- Risks: endpoint model scope creep — model precedence only, not
  endpoint policy.
- Acceptance: UDR vs service-endpoint probe matches Learn behaviour;
  exported Terraform passes `terraform validate` in CI or evidence
  recorded with date.

### P2-6 Playhead ↔ node highlight sync; hierarchy click-to-highlight
- Value: traffic viz teaching value (Stage 12); hierarchy navigation.
- Dependencies: none. Complexity: M each.
- Risks: low; visual only.
- Acceptance: playback step highlights current hop node; hop click
  focuses inspector; hierarchy node click highlights its resources.

## P3 — Advanced capabilities (Milestone M4, each needs explicit approval)

Ordered by learning value per effort, all gated on P1-1 unfreeze:

1. **Next resources** (from 46 catalog-only, network-learning fit):
   `disk-storage` (P2-3, first), `sql-managed-instance` (VNet
   injection teaching), `queue-storage` + `table-storage`
   (service-endpoint/private-endpoint teaching with P2-5),
   `app-configuration` + `static-web-apps` (common beginner asks).
   Each: docs-verified behaviour + tests before SIMULATABLE label;
   diagram-only until then. Complexity M each.
2. **AVNM security admin rules** — evaluated before NSGs in Azure
   (Stage 11 gap); only after P2-1/P2-2. Complexity L.
3. **Policy evaluation** — governance chain exists (Phase 2), engine
   does not; separate design + Learn verification. Complexity L.
4. **Account recovery** — MISSING today; needs email/identity design
   decision from Alex before any code. Complexity M.
5. **Bahasa Indonesia toggle (D4)** — PARK; revisit only with G2
   evidence that language blocks comprehension. Complexity M.
6. **Collaboration / live ARM-OAuth / WAF scoring** — PARK explicit;
   live ARM changes the security model (credentials, mutation) and
   needs its own threat model + approval. Complexity L.
7. **Catalog breadth >93** — only docs-validated, diff approved by
   Alex, after P1-1. Never silent mutation.

## Defect & debt registers (summary, source stages)

- Defects open: draft loss (P0-1), blank-page crash mode (P0-2),
  silent catalog failure (P0-2), two-tab silent overwrite (P1-2),
  augmented-rule rejection (P2-1). No critical/wrong-allow defect.
- Debt: shell monoliths (P1-5), 4-source drift (P1-1), SQLite
  ceiling + single VM (accept for beta; revisit only with usage
  evidence), no code-splitting (P1-4), `arm_type` mostly MISSING in
  registry (fill only from verified docs, per type, during P1-1).

## Recommended next milestone

**M1 Trust tranche (P0-1 → P0-5), in that order.** It is small,
mostly frontend/process, and it is the difference between "public
beta we hope survives" and "beta we can invite testers to". M2 starts
only after G2 evidence lands, because tester findings may reorder P1.

## Decisions requiring Alex approval

1. Approve M1 execution (P0-1 + P0-2 code; P0-3 push/CI/PR actions
   listed above; P0-4 testers; P0-5 VM facts).
2. D1 product promise wording (due 27 Dec 2026) + keep-public /
   private-only / pause verdict after G2.
3. Any P3 item — none starts on roadmap approval alone.

```
STAGE: 14 Next Development Roadmap
STATUS: PASS WITH LIMITATIONS (roadmap only, nothing implemented)
EVIDENCE: Stage 9-13 reports; catalog 93/47 counted from source;
  HEAD 243d961, production footer b30ee69, GitHub f32251b
KNOWN LIMITATIONS: priorities are expert review until G2 user
  evidence; P0-3/P0-4/P0-5 blocked on Alex actions, not code
NEXT: M1 Trust tranche on approval
DECISION REQUIRED: Approve M1? Or D1/G2 first?
```
