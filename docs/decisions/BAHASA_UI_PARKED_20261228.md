# Bahasa Indonesia UI toggle — PARKED (28 Dec 2026)

Status: **PARKED, not shipped.** Decision owner: Alex (checklist D4,
still open). Assessed 28 Dec 2026 in the approved phase-3 window
alongside account recovery (which shipped; see RELEASE_R1_CHECKLIST).

## Why not shipped in this window

1. **D4 is an explicit open Alex decision** ("Bahasa Indonesia toggle
   R1 vs PARK", docs/RELEASE_R1_CHECKLIST.md). Shipping a toggle
   pre-empts it; the phase-3 brief allowed implementation only where
   no Alex decision is needed.
2. **The string surface is not "main UI" sized.** User-visible copy
   lives in App.tsx (~2,200 lines), LabsPanel/MvpLabsPanel/ParityPanel
   (~1,000 lines), labs.ts content, catalog copy + config schemas
   (registry-generated), and backend simulation explanations
   (app/engine.py) returned as API text. A clean toggle needs an i18n
   layer across frontend *and* backend message catalogues, not a
   header dictionary.
3. **A partial toggle produces a mixed-language UI** (Indonesian chrome,
   English labs/inspector/results) for exactly the beginner user the
   product promise targets, and G2 comprehension testing (2 non-IT
   testers) has not passed yet even in English. Mixed UI would make
   that gate uninterpretable.
4. **Terminology needs a glossary ruling**: which Azure terms stay
   English (VNet, subnet, NSG rule, peering) vs translate, and whether
   lab/exam vocabulary mirrors AZ-104/AZ-700 English. That is a product
   decision, not a translation task. Machine-translating without it
   risks teaching wrong terms.

## What shipping it properly takes (estimate, not commitment)

- Phase A: extract strings behind a typed dictionary (en/id) for
  chrome + account + catalog; locale persisted, `lang` attribute set;
  Playwright locators kept on the English default (353 locator calls
  across 19 specs assume English accessible names).
- Phase B: labs content + inspector/config labels.
- Phase C: backend engine/diagnostic messages via message codes, so
  the API stops returning pre-rendered English sentences.
- Each phase: dictionary parity test (no missing keys), phone-width
  check (Indonesian strings run longer), axe pass.

## Decision needed from Alex

D4: (a) keep PARK until G2 passes, (b) approve Phase A only as a
labelled partial ("Bahasa — menu utama") accepting mixed UI, or
(c) approve the full A→C sequence with a terminology glossary ruling.
Recommendation: (a); revisit after G2, when tester evidence says
whether language or concepts are the comprehension blocker.
