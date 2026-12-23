#!/usr/bin/env bash
# Local CI gate (no GitHub Actions workflow by owner decision) — no deploy.
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${PYTHON:-}"
if [ -z "$PY" ]; then
  if [ -x .venv/bin/python ]; then PY=.venv/bin/python; else PY=python3; fi
fi
echo "== pytest =="
"$PY" -m pytest tests/ -q
echo "== JSON validation =="
"$PY" -c "import glob,json; [json.load(open(p)) for p in glob.glob('app/scenarios/*.json')]; json.load(open('app/catalog.json')); print('JSON OK')"
if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
  echo "== docker build =="
  docker build -t azure-playground:ci .
else
  echo "== docker build SKIPPED (no docker daemon here; CI runs it) =="
fi
echo "CI GATE PASS"
