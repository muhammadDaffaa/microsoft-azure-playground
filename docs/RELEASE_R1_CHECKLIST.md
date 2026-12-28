# Azure Playground — R1 Release Checklist

Single source of truth for R1 "siap dipakai". Source: R1 Remap Guide v1.0
(24 Dec 2026, Alex). Office rows link here; they do not duplicate status.

Product promise (proposed, D1 approval pending — Alex, due 27 Dec 2026):
"Draw a small Azure network, run a connection test, and understand why it
worked or was blocked — no Azure account needed."
Primary user: beginner. Secondary: AZ-104/AZ-700 learner. Tertiary: presales demo.
Modes: **Learn** (labs) · **Build** (build + configure) · **Test** (simulate + troubleshoot).

## Feature freeze (PARK until R1 gate passes)
Catalog expansion >93 · connected/OAuth ARM · new MCP tools ·
Bicep gap filling · lab 10+ · Bahasa Indonesia toggle (D4 PARKED
28 Dec 2026 — docs/decisions/BAHASA_UI_PARKED_20261228.md; D4 decision
still Alex's: keep parked until G2 / partial chrome-only / full i18n).
Account recovery SHIPPED 28 Dec 2026 (Alex-approved phase 3): 8
single-use recovery codes at registration, hashed at rest, reset
revokes all sessions, logged-in regeneration with passphrase re-entry
(covers pre-recovery accounts); no email collected.
WON'T: WAF pillars feature, classic UI, Microsoft/Azure logo lockup.

## UX items
| ID | Item | Phase | Status |
|---|---|---|---|
| UX-01 | Top bar hierarchy: name+Saved, 3 mode tabs, Share, File▾, Export▾, Account | 1 | done 24 Dec 2026 |
| UX-02 | 3 modes Learn/Build/Test; inactive-mode panels hidden | 1 | done 24 Dec 2026 |
| UX-03 | Project name inline-editable with ✎ | 1 | done 24 Dec 2026 |
| UX-04 | Lab panel: Goal → Steps (live ✓) → Hint → Check my work | 3 | done 24 Dec 2026 |
| UX-05 | Welcome card: guided lab / example / blank canvas | 3 | done 24 Dec 2026 |
| UX-06 | Catalog default playable-only; "Diagram only" badge, no internal jargon | 4 | done 24 Dec 2026 |
| UX-07 | Every service: one plain line + analogy | 4 | done 24 Dec 2026 |
| UX-08 | Inspector header = product name + resource name; id under Advanced | 4 | done 24 Dec 2026 |
| UX-09 | Private IP helper + inline validation (subnet range, 5 reserved IPs) | 4 | done 24 Dec 2026 |
| UX-10 | Delete confirm + Undo toast | 4 | done 24 Dec 2026 |
| UX-11 | Edges = real association only; test path = animated overlay | 5 | done 24 Dec 2026 |
| UX-12 | NSG badge on subnet/NIC; inspector shows default + custom rules | 4 | done 24 Dec 2026 |
| UX-13 | React Flow zoom Controls icons visible | 2 | done 24 Dec 2026 |
| UX-14 | One theme, WCAG AA contrast ≥4.5:1 | 2 | done 24 Dec 2026 |
| UX-15 | Result card plain-language; bottom panel collapses in Build | 5 | done 24 Dec 2026 |
| UX-16 | Official icons where the V25 set has them (verify), else labelled glyph | 2 | done 24 Dec 2026 |
| UX-17 | Disabled controls say why ("Save the project to share it") | 1 | done 24 Dec 2026 |
| UX-18 | Phone scope: view + run test + lab steps + inspector bottom sheet | 6 | done 24 Dec 2026 |
| UX-19 | Footer build hash + deploy date + env; saved/unsaved indicator | 1 | done 24 Dec 2026 |

## Release gate (done = journey, not unit tests)
| Gate | Criterion | Evidence | Status |
|---|---|---|---|
| G1 Journey | New user finishes basic-vnet unaided ≤10 min | EV-01 Playwright journey | done 24 Dec 2026 (local) |
| G2 Comprehension | 2 non-IT testers explain why a packet was blocked | EV-02 test notes (D3) | open |
| G3 Visual | Desktop 1366×768 + phone 390×844 screenshots, every mode | EV-03 (EV-03a = baseline) | done 24 Dec 2026 (local) |
| G4 A11y | axe 0 critical/serious; keyboard reachable | EV-04 | done 24 Dec 2026 (local) |
| G5 Regression | pytest + Vitest + build PASS | EV-05 | done 24 Dec 2026 (local) |
| G6 Production | Footer build hash = GitHub HEAD; G1 journey on production | EV-06 | done 24 Dec 2026 (footer f32251b = GitHub HEAD; welcome → guided lab → basic-vnet 100/100 in 3.0s on production, console clean; EV-06-prod-journey.png) |
| G7 Isolation | 3 parallel anonymous sessions isolated | EV-07 | done 24 Dec 2026 (3 sessions create 201, own 200, cross 404; share create/list/revoke 201/200/200, other-session shares 404; probes deleted) |

## Phases
0 Freeze+setup · 1 IA (UX-01,02,03,17,19) · 2 Visual (UX-13,14,16) ·
3 Onboarding+Learn (UX-04,05) · 4 Catalog+Inspector (UX-06–10,12) ·
5 Test mode (UX-11,15) · 6 Mobile (UX-18) · 7 QA G1–G5 ·
8 Deploy+live validate G6,G7 (Alex: VM on + approve activity list) ·
9 Evaluation verdict (keep public / private-only / pause / next tranche).

One phase = one commit. UI copy English plain language; no internal jargon
("MISSING", "catalog-only", node ids) in the UI. Findings outside the phase
are notes, not work.

## Open decisions (Alex)
D1 product promise + target user (due 27 Dec 2026) · D2 install skill/tools
(done 24 Dec 2026) · D3 two non-IT testers (before Phase 7) ·
D4 Bahasa Indonesia toggle R1 vs PARK (before Phase 4) ·
D5 VM on for Phase 8 (after Phase 7).
