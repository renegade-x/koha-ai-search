#!/usr/bin/env sh
# Secret scan of the working tree and git history (see scripts/scan_secrets.py).
# Uses detect-secrets from requirements-dev.txt. Output: reports/secret_scan.json
set -e
cd "$(dirname "$0")/.."
PY="${PYTHON:-python}"
"$PY" scripts/scan_secrets.py --json-out reports/secret_scan.json
