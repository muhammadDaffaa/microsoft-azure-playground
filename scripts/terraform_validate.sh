#!/usr/bin/env bash
# Terraform export validation (M3): generate Terraform for the
# representative topology (frontend/src/terraformFixture.ts — VNet/
# subnet/NSG augmented + service tags/route table/peering both
# directions/managed disk) with the real exporter, then run
#   terraform fmt -check -diff
#   terraform init -backend=false
#   terraform validate
# against a pinned azurerm provider. No Azure credentials, no plan,
# no apply — validate only checks HCL + provider schema.
#
# CI installs a pinned Terraform (see .github/workflows/ci.yml) and
# sets TF_REQUIRED=1, so a missing binary fails the gate there.
# Locally, without a terraform binary this prints an honest SKIP
# (a brace-balance syntax sanity check only — NOT terraform validate)
# and exits 0, unless TF_REQUIRED=1.
# Overrides: TERRAFORM_BIN=/path/to/terraform, TF_WORKDIR=/path
# (default: a mktemp dir; the azurerm provider download is ~200 MB).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TF="${TERRAFORM_BIN:-terraform}"
AZURERM_VERSION="4.81.0"

WORK="${TF_WORKDIR:-$(mktemp -d)}"
mkdir -p "$WORK"
cleanup() { if [ -z "${TF_WORKDIR:-}" ]; then rm -rf "$WORK"; fi; }
trap cleanup EXIT

ROLLDOWN="$ROOT/frontend/node_modules/.bin/rolldown"
if [ ! -x "$ROLLDOWN" ]; then
  echo "terraform-validate: $ROLLDOWN missing — run 'npm ci' in frontend/ first" >&2
  exit 1
fi
"$ROLLDOWN" "$ROOT/frontend/scripts/generate-terraform-fixture.ts" \
  --format esm --platform node --file "$WORK/generate.mjs" >/dev/null
node "$WORK/generate.mjs" > "$WORK/main.tf"

# Provider pin lives in the harness, not the export: the export stays
# paste-able into an existing configuration (its header says what it
# requires); here we validate it against one known azurerm schema.
cat > "$WORK/providers.tf" <<EOF
terraform {
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "$AZURERM_VERSION"
    }
  }
}

provider "azurerm" {
  features {}
}
EOF

if ! command -v "$TF" >/dev/null 2>&1; then
  if [ "${TF_REQUIRED:-}" = "1" ]; then
    echo "terraform-validate: terraform binary not found and TF_REQUIRED=1" >&2
    exit 1
  fi
  # Honest fallback: syntax sanity only, never labelled validate.
  python3 - "$WORK/main.tf" <<'PY'
import sys
text = open(sys.argv[1]).read()
depth = 0
for line in text.splitlines():
    if line.lstrip().startswith('#'):
        continue
    depth += line.count('{') - line.count('}')
    assert depth >= 0, 'unbalanced closing brace'
assert depth == 0, f'unbalanced braces: depth {depth}'
print(f'syntax sanity OK ({len(text.splitlines())} lines, braces balanced)')
PY
  echo "terraform-validate: SKIP — no terraform binary on PATH;" \
    "fmt/init/validate NOT run (CI runs them with a pinned Terraform)"
  exit 0
fi

export TF_IN_AUTOMATION=1 CHECKPOINT_DISABLE=1
echo "== $("$TF" version | head -1), azurerm $AZURERM_VERSION (pinned) =="
echo "== terraform fmt -check -diff =="
"$TF" -chdir="$WORK" fmt -check -diff
echo "== terraform init -backend=false =="
"$TF" -chdir="$WORK" init -backend=false -input=false -no-color
echo "== terraform validate =="
"$TF" -chdir="$WORK" validate -no-color
echo "terraform-validate: PASS (fmt + init -backend=false + validate; no plan/apply)"
