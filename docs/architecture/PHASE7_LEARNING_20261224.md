# Phase 7 — Learning Platform (24 Dec 2026)

Status: PASS WITH LIMITATIONS. Auto-approved by Alex through last phase.
Not deployed yet; batch deploy after Phase 8.

## Already verified before this phase
9 guided labs (Goal → Steps → Hint → Check my work), rename-robust
validator over fresh simulation, completion in localStorage, run
history + replay.

## Shipped this phase
- Learning path metadata: every lab carries `track` + `level` (1–3)
  in list/detail API; lab list UI shows `track L<level>`.
  Tracks: Foundations, Failure scenarios, Routing, Hybrid, Security.
- Two new labs (11 total), both failure-first:
  - `nic-nsg-troubleshooting`: subnet allows, NIC-level NSG denies;
    fix the second scope.
  - `stopped-vm-failure`: routing/NSG correct, destination VM stopped;
    network-allowed ≠ application connectivity; start the VM.
- Validators reuse fresh-simulation checks; no answer leak.

## Evidence
- pytest 166 PASS (163 + 3 new `test_phase7_learning.py`:
  path metadata, stopped-VM fail→pass, NIC-NSG fail→pass).
- Vitest 73 PASS, frontend build PASS.

## Known limitations
- Progress is per-browser localStorage, not account-synced.
- No certificate/score sharing; completion report exists per run.
