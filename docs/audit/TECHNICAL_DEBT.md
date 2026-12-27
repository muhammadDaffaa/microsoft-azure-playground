# Technical Debt Register

Status: PROPOSED (23 Dec 2026), from the Phase 0 audit. Severity = impact on
the transformation, not blame: most items were correct shortcuts for a
two-day prototype that now needs to become a simulator.

## P0 — blocks or misleads the transformation

1. **Edges carry no semantics.** Project edges are validated and stored, but
   `/api/simulate` accepts only nodes/controls/down_zones/mode/attack/seed.
   Users reasonably believe wiring matters; today it does not. Fix: typed
   connection model (`docs/architecture/CONNECTION_MODEL.md`) consumed by the
   simulation core; until then, UI copy must not imply connectivity.
2. **Documentation/deployment drift.** README + MCP header + `/api/components`
   describe ON HOLD / Pi / LAN-only; production is a public Azure VM.
   Compose in repo binds Pi IPs; VM deployment definition unversioned.
   Fix: reconcile docs, version the VM compose (no secrets), state MCP
   exposure decision explicitly.
3. **No project schema version.** JSON blobs with inline `ALTER TABLE`
   migrations; import/export has no version negotiation. The networking model
   changes the shape fundamentally. Fix: `schema_version` + migration path +
   import validation before new resource types ship.
4. **Frontend monolith.** One 107 KB HTML file, inline handlers, global mutable
   state, string-assertion tests. Nested containers/ports/undo-redo cannot be
   added safely at this structure. Fix: modular TypeScript frontend
   (see ADR-002) with the existing UI kept running until parity gates pass.

## P1 — correctness, security, operability

5. **No dependency lockfile**; Docker image runs as root, no healthcheck,
   base image unpinned by digest. Fix: lock (pip-tools/uv), non-root user,
   healthcheck, digest pin.
6. **Public anonymous writes without rate limiting.** 50 items/session cap
   exists; request-rate, payload-size (REST), and abuse controls do not
   (MCP has a 256 KiB bound; REST project payload bounded only by field
   maxima). Fix: body-size limit, per-IP/session rate limit at app or edge,
   documented choice.
7. **SQLite concurrency ceiling.** Single-file DB, connection-per-call,
   `CREATE TABLE IF NOT EXISTS` on every `db()` call. Fine for current scale;
   document the ceiling and the trigger for Postgres (accounts/collaboration),
   do not migrate pre-emptively.
8. **MCP allowlist vs public host** (see audit). Decide: private-only MCP
   (document + verify rejection) or public MCP with deliberate allowlist +
   rate limits. Silence is the debt.
9. **Catalog/config duplication risk.** Catalog JSON, `resource_config.py`
   schemas, pricing baselines, and frontend role logic each encode per-service
   facts. New resource types must enter through one registry
   (`docs/architecture/RESOURCE_SCHEMA.md`) or drift multiplies.
10. **Test execution evidence.** 38 test functions exist; this audit could not
    run them (deps absent in audit env) and latest CI status was not verified
    here. Fix: CI badge/status check in release routine; add frontend and
    contract tests with the new core.

## P2 — quality and scale

11. Scores (Resilience/Security) are rubric outputs without a published rubric
    in-repo; label as Playground rubric wherever shown (partially done).
12. Region availability is a category model; per-product truth requires the
    Products-by-region source. Keep the honest label; schedule snapshot refresh.
13. Icon set: 91/93 services; Entra ID/Fabric fall back to generic glyphs;
    Microsoft icon terms (diagrams/training) must be re-checked before any
    commercial use. Record licence basis in repo (NOTICE exists).
14. Accessibility: text twin and reduced-motion exist; full keyboard canvas
    operation, focus management, and contrast audit are not evidenced.
15. Observability: `/health` only; no structured logs/metrics/error tracking
    for the public deployment. Minimal: request logs + error counts, no PII.
16. `app/main.py` mixes routing, hierarchy validation, presets, and persistence
    (577 lines); split by domain when the simulation core lands, not before.

## Debt policy going forward

New simulation behaviour ships with: schema entry, docs citation + checked
date, unit tests, and capability-status update in the same change. A feature
that cannot meet that bar stays `VISUAL`/`CONFIGURABLE` and says so in the UI.


## Reconciliation (Phase 2 Foundation, 24 Dec 2026)

Verified against repo HEAD after R1 + Phase 2 slices; original items above
kept for history, status now:

1. Edges semantics — CLOSED for topology: typed connections + v4 typed
   relationships (containment/association/connectivity/dependency/visual);
   visual never affects simulation.
2. Docs/deployment drift — PARTIAL: README/R1 checklist current; VM compose
   live definition still UNVERIFIED in repo; MCP exposure allowlist explicit.
3. Schema version — CLOSED: v1/v2 legacy, v3 topology, v4 governance +
   relationships opt-in, lossless v3->v4 upgrade tested, unknown = 422.
4. Frontend monolith — CLOSED: React/TypeScript workspace, classic removed.
5. Lockfile/non-root/healthcheck — CLOSED (requirements.lock, Dockerfile);
   base-image digest pin still OPEN.
6. Rate limiting — CLOSED: app rate limit + caps + body cap at edge.
7. SQLite ceiling — OPEN by decision (ADR-005/TDR-03): revisit only on
   measured write contention or approved collaboration.
8. MCP allowlist — CLOSED: explicit hostname allowlist, read/simulate only.
9. Catalog duplication — PARTIAL: registry v2 single-source fields landed
   Phase 2; frontend copy/pricing generation from registry still OPEN.
10. Test evidence — CLOSED locally (pytest/Vitest/Playwright/axe gates);
    GitHub Actions workflows permission still OPEN (owner Alex).
16. main.py split — OPEN: governance extracted to app/governance.py Phase 2;
    full api/ route split is next slice (Phase 3), behaviour-preserving.
