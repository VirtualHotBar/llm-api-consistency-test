#!/bin/bash
# Rebuild both reports and verify detached timestamp and provenance receipts.
set -euo pipefail
cd "$(dirname "$0")/../.."
repo=VirtualHotBar/llm-api-consistency-test
paired=review/2026-12-25/paired
ca=${CA_FILE:-/etc/ssl/certs/ca-certificates.crt}
test -s "$ca"
bash review/2026-12-25/verify.sh
for tsa in digicert sectigo; do
  openssl ts -verify -data "$paired/SHA256SUMS" -in "$paired/manifest-$tsa.tsr" -CAfile "$ca"
done
(cd "$paired" && sha256sum -c --strict SHA256SUMS)
gh attestation verify "$paired/paired-evidence.tar.gz" --repo "$repo" \
  --cert-identity "https://github.com/$repo/.github/workflows/paired.yml@refs/heads/main" \
  --source-digest 987707e115b2663abd767c1d3fff4d48f333700b --source-ref refs/heads/main \
  --deny-self-hosted-runners --bundle "$paired/paired-evidence.sigstore.json"
python3 -B - <<'PY'
from pathlib import Path
import base64, json
d = Path('review/2026-12-25/paired')
b = json.loads((d/'paired-evidence.sigstore.json').read_bytes())
stmt = json.loads(base64.b64decode(b['dsseEnvelope']['payload'], validate=True))
meta = stmt['predicate']['runDetails']['metadata']
run = 'https://github.com/VirtualHotBar/llm-api-consistency-test/actions/runs/51731403727/attempts/1'
if meta['invocationId'] != run:
    raise ValueError("Unexpected run")
entry, = json.loads((d/'rekor.json').read_bytes()).values()
witness, = b['verificationMaterial']['tlogEntries']
if (entry['logIndex'] != int(witness['logIndex']) or
        entry['integratedTime'] != int(witness['integratedTime']) or
        entry['body'] != witness['canonicalizedBody']):
    raise ValueError("Transparency entry does not match")
print("Public log index", entry['logIndex'])
PY
python3 -B verify_paired.py "$paired/paired-evidence.tar.gz" --mode live --size 48
tar -xOzf "$paired/paired-evidence.tar.gz" paired-evidence/plan.json | cmp - paired-plan/plan-48.json
python3 -B analyze_paired.py "$paired/paired-evidence.tar.gz" --mode live --size 48 | cmp - "$paired/RESULTS.md"
echo 'Paired manifest, prior plan, signature, run ID and results checked.'
