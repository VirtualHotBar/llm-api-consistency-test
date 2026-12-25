#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
for signer in digicert sectigo; do
  openssl ts -verify -data fingerprint-plan/SHA256SUMS -in "fingerprint-plan/manifest-$signer.tsr" \
    -CAfile "${CA_FILE:-/etc/ssl/certs/ca-certificates.crt}"
done
# The receipt covers the paths at the sampling commit, including the shared library.
sed -e 's|  \./fingerprint.yml$|  .github/workflows/fingerprint.yml|' \
    -e 's|  \./plan.json$|  fingerprint-plan/plan.json|' \
    -e 's|  \./METHOD.md$|  fingerprint-plan/METHOD.md|' fingerprint-plan/SHA256SUMS | sha256sum --check --strict
python3 -B - <<'PY'
from pathlib import Path
from fingerprint import encode, frozen_plan
if Path("fingerprint-plan/plan.json").read_bytes() != encode(frozen_plan()) + b"\n":
    raise ValueError("Different request plan")
PY
