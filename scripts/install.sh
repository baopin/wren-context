#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
chmod +x scripts/python
${PYTHON:-python3.12} -m venv .venv
.venv/bin/python -m pip install --retries 0 -r requirements.lock
npm ci --prefix web --legacy-peer-deps --no-audit --no-fund --fetch-retries=0
npm run styles --prefix web
NEXT_TELEMETRY_DISABLED=1 npm run build --prefix web

./scripts/python scripts/package_source.py
./scripts/python scripts/check_release.py
