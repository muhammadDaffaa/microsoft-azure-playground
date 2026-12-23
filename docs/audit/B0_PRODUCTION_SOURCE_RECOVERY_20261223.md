# B0 — Production source recovery & CI (23 Dec 2026)

Approved: owner "approve" 23 Dec 2026 (Phase B step B0). No deploy, no
production configuration change, no Pocket Ledger contact. Production was
read via Pi -> Azure VM SSH (read-only commands + source tarball download;
`.env`, `data/`, Caddy certs were NOT copied).

## Recovered production source — VERIFIED identical to repo HEAD

- Production: https://azureplayground.eastasia.cloudapp.azure.com/
  (VM `lab-azure-playground`, app on data disk `/mnt/azure-playground`,
  source dir `/mnt/azure-playground/app`).
- Containers: `azure-playground` (healthy) + `azure-playground-caddy`.
  Compose services: `azure-playground`, `caddy`.
- App image: `azure-playground-azure-playground`,
  image ID `sha256:78b84f975d2432256e5511383e6ed4a0661cd00f8df7089f8b640e4a08d936e5`,
  created 2026-12-23T04:36:19Z (data-disk redeploy).
- File comparison: production source tree = **153 files**, repo tracked
  files at HEAD `f82edcc` = **153 files**. SHA-256 per file: **153/153
  identical**, no file only in production, none only in repo. (The one
  working-tree diff, `.gitignore`, is the uncommitted local frontend
  ignore lines; production matches HEAD `.gitignore` exactly.)
- Recovered tarball archived outside the repo:
  `~/workspace/azure-playground-recovered/prod-source-20261223.tgz`
  sha256 `7f3a78333c77541ad94fb658ec49fe8b8a05a8be6f5bc50c39e07dbbae37548f`.
  Raw read-only audit output: `docs/audit/recovered/prod-audit-20261223.txt`
  (checksums, image, compose services, env var NAMES only).
- Env var names on app container: DATA_DIR, MCP_ALLOWED_HOSTS,
  MCP_ALLOWED_ORIGINS, PUBLIC_SESSIONS (+ base image LANG/PATH/etc.).
  Values were not read or printed.
- `/openapi.json` 404 in production is **intentional edge policy**, not a
  build difference: Caddyfile blocks `/docs`, `/redoc`, `/openapi.json`
  with 404. Cause of the Phase A UNVERIFIED item is now closed.
- Catalog 93 / playable 47 in production = repo. The old 103/53 note is
  stale and removed from README/backlog in this step.

**Conclusion: repo HEAD `f82edcc` is the production source of truth.**
No unpushed production code exists to lose. B1+ may overwrite production
only through the normal approved deploy path.

## CI restore

- `.github/workflows/ci.yml` restored (push master + PR): Python 3.13,
  `pip install -r requirements.lock`, `pytest tests/ -q`, scenario/catalog
  JSON validation, Docker build. No deploy from CI.
- `scripts/ci.sh` mirrors the same gate locally (venv or system python),
  so the gate is executable even before GitHub Actions permission lands.
- Known blocker from 23 Dec 2026: the Muse GitHub App installation lacks
  `workflows` permission, so a snapshot push containing
  `.github/workflows/` was rejected 403 and the workflow was removed in
  `f82edcc`. B0 re-attempts the push; result recorded below after attempt.

## Push attempt result (23 Dec 2026)

- Branch `b0-source-ci` created on GitHub from `master` (`1c0beb6`).
- Snapshot push including `.github/workflows/ci.yml`: **rejected 403**
  `Resource not accessible by integration` at create-tree — the Muse
  GitHub App installation still lacks `workflows` permission. Nothing was
  pushed in that attempt.
- Same snapshot without the workflow file: **pushed OK**, branch head
  `49d7914` (scripts/ci.sh, README, backlog, this record, re-audit report,
  recovered audit output).
- Local commit `834450e` on branch `b0-source-ci` contains the workflow
  file ready to push. Owner action to finish CI restore: grant the Muse
  GitHub App `workflows` permission (GitHub Settings -> Applications ->
  Muse -> repository permissions), or add `.github/workflows/ci.yml`
  manually in the GitHub UI from the local file. Until then the executable
  gate is `scripts/ci.sh` (72 tests PASS + JSON OK, 23 Dec 2026).
