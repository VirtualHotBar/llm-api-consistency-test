#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
repo=VirtualHotBar/llm-api-consistency-test
sha=79a9374cbb2f13d0340f1e0e3c4b8cd7b9fdcbd5
d=fingerprint-plan/live
bash fingerprint-plan/verify.sh
for signer in digicert sectigo; do
  openssl ts -verify -data "$d/SHA256SUMS" -in "$d/manifest-$signer.tsr" \
    -CAfile "${CA_FILE:-/etc/ssl/certs/ca-certificates.crt}"
done
(cd "$d" && sha256sum -c --strict SHA256SUMS)
for p in minimax sophnet; do
  file="$d/fingerprint-$p.tar.gz"
  gh attestation verify "$file" --repo "$repo" \
    --cert-identity "https://github.com/$repo/.github/workflows/fingerprint.yml@refs/heads/main" \
    --source-ref refs/heads/main --source-digest "$sha" --deny-self-hosted-runners \
    --bundle "$d/fingerprint.sigstore.json"
  python3 -B verify_fingerprint.py --mode live --provider "$p" "$file"
  tar -xOzf "$file" evidence/plan.json | cmp - fingerprint-plan/plan.json
done
python3 -B - <<'PY'
import base64
import hashlib
import json
import sys
from pathlib import Path
from verify_fingerprint import verify
d = Path("fingerprint-plan/live")
bundle = json.loads((d/"fingerprint.sigstore.json").read_bytes())
statement = json.loads(base64.b64decode(bundle["dsseEnvelope"]["payload"], validate=True))
run = "https://github.com/VirtualHotBar/llm-api-consistency-test/actions/runs/51735798356/attempts/1"
if statement["predicate"]["runDetails"]["metadata"]["invocationId"] != run:
    sys.exit("Wrong run")
if len(statement["subject"]) != 2:
    sys.exit("Both archives must be signed together")
subjects = {v["name"]: v["digest"]["sha256"] for v in statement["subject"]}
entry, = json.loads((d/"rekor.json").read_bytes()).values()
witness, = bundle["verificationMaterial"]["tlogEntries"]
if (entry["logIndex"] != 4581284954 or entry["logIndex"] != int(witness["logIndex"]) or
        entry["body"] != witness["canonicalizedBody"] or
        entry["integratedTime"] != int(witness["integratedTime"])):
    sys.exit("Transparency log mismatch")
by_model = {}
for provider in ("minimax", "sophnet"):
    file = d/f"fingerprint-{provider}.tar.gz"
    if subjects.get(file.name) != hashlib.sha256(file.read_bytes()).hexdigest():
        sys.exit("Subject mismatch")
    rows, _ = verify(file, "live", provider)
    for model in ("MiniMax-M4", "MiniMax-M3"):
        success = [r for r in rows if r["model"] == model and r["status"] == "ok"]
        positive = [r for r in success if (r["reasoning_tokens"] or 0) > 0]
        with_text = [r for r in positive if (r["reasoning_chars"] or 0) > 0]
        print(provider, model, "positive reasoning and separate text", len(with_text), "/", len(positive))
        by_model[provider, model] = {r["case"]: r["prompt_tokens"] for r in success
                                     if r["prompt_tokens"] is not None}
for model in ("MiniMax-M4", "MiniMax-M3"):
    a, b = by_model["minimax", model], by_model["sophnet", model]
    keys = a.keys() & b.keys()
    print(model, "same prompt_tokens", sum(a[k]==b[k] for k in keys), "/", len(keys))
PY
python3 -B compare_fingerprints.py --mode live --minimax "$d/fingerprint-minimax.tar.gz" \
  --sophnet "$d/fingerprint-sophnet.tar.gz" | cmp - "$d/RESULTS.md"
echo "Pair of archives, source, plan, signature, Rekor, timestamps and derived report verified."
