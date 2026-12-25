#!/bin/bash
# Run with bash from a reviewed checkout. OpenSSL uses the verifier's trust store.
set -euo pipefail
cd "$(dirname "$0")/../.."
repo=VirtualHotBar/llm-api-consistency-test
old=history/2026-12-25
review=review/2026-12-25
live="$review/live"
ca=${CA_FILE:-/etc/ssl/certs/ca-certificates.crt}
tmp=$(mktemp -d)
trap 'rm -f "$tmp"/recomputed.md; rmdir "$tmp"' EXIT
test -s "$ca"
(cd "$old" && sha256sum -c --quiet SHA256SUMS)
for signer in digicert sectigo; do
  openssl ts -verify -data "$old/SHA256SUMS" -in "$old/manifest-$signer.tsr" -CAfile "$ca"
  openssl ts -verify -digest "$(cut -d' ' -f1 "$old/attachment.sha256")" -in "$old/proofs/attachment-$signer.tsr" -CAfile "$ca"
  openssl ts -verify -data paired-plan/SHA256SUMS -in "paired-plan/manifest-$signer.tsr" -CAfile "$ca"
done
for file in evidence.tar.gz evidence.sigstore.json rekor.json; do
  grep -F "  ./$file" paired-plan/SHA256SUMS | (cd "$live" && sha256sum --check --strict)
done
grep -F '  ./historical-checksums.txt' paired-plan/SHA256SUMS | sed 's| ./historical-checksums.txt$| SHA256SUMS|' | (cd "$old" && sha256sum --check --strict)
(cd paired-plan && grep '  \./plan-.*json$' SHA256SUMS | sha256sum --check --strict)
python3 -B "$review/crosscheck.py" "$old" "$live/evidence.tar.gz" "$live/evidence.sigstore.json" > "$tmp/recomputed.md"
cmp "$review/RESULTS.md" "$tmp/recomputed.md"
python3 -B verify.py "$live/evidence.tar.gz" --mode live
python3 -B - <<'PY'
import json, pathlib
p = pathlib.Path("review/2026-12-25/live")
r = json.loads((p/"rekor.json").read_text())
entry, = r.values()
witness, = json.loads((p/"evidence.sigstore.json").read_text())["verificationMaterial"]["tlogEntries"]
if (entry["logIndex"] != 4581137662 or entry["body"] != witness["canonicalizedBody"]
        or entry["logIndex"] != int(witness["logIndex"])
        or entry["integratedTime"] != int(witness["integratedTime"])):
    raise ValueError("Rekor entry differs from the signed bundle")
print("Saved Rekor entry and batch summaries match.")
PY
gh attestation verify "$live/evidence.tar.gz" --repo "$repo" \
  --cert-identity "https://github.com/$repo/.github/workflows/evidence.yml@refs/heads/main" \
  --source-digest 8ac189e40712a807f8d7cd273b8470c004284bec --source-ref refs/heads/main \
  --deny-self-hosted-runners --bundle "$live/evidence.sigstore.json"
echo 'Verified the historical digests, two timestamps per manifest, 36 recorded observations and the hosted artifact signature.'
