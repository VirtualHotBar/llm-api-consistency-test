"""Validate one provider's redacted, fixed-plan evidence. Check signatures separately."""

import argparse
from collections import Counter
from datetime import datetime
import json
from pathlib import Path
import re
import sys
import tarfile
import zlib

from fingerprint import frozen_plan, observed, METRICS, MODELS, TARGETS
from probe import FINISH, MAX_BYTES, sha
from verify import canonical, check, COUNTS, DIGESTS, HASH
from verify_paired import FILES, read_files

KEYS = set(METRICS) | {
    "seq", "schema", "model", "mode", "provider", "case", "request_sha256",
    "started_at", "elapsed_ms", "http_status", "status", "error_code",
    "response_bytes", "response_sha256", "x_request_id_sha256", "logprobs_state",
}


def check_row(r, req, mode, provider):
    check(type(r) is dict and set(r) == KEYS, "fields")
    fixed = {k: req[k] for k in ("seq", "case", "model", "request_sha256")}
    fixed.update(schema=3, provider=provider, mode=mode)
    check(canonical({k: r[k] for k in fixed}) == canonical(fixed), "case mismatch")
    check(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z",
                       r["started_at"]), "timestamp")
    datetime.fromisoformat(r["started_at"])
    for key in DIGESTS | {"x_request_id_sha256"}:
        check(r[key] is None or HASH.fullmatch(r[key]), "digest")
    for key in COUNTS | {"tool_count"}:
        check(r[key] is None or (type(r[key]) is int and 0 <= r[key] < 2**31), "count")
    check(r["elapsed_ms"] is not None and (r["response_bytes"] or 0) <= MAX_BYTES, "size")
    check(r["response_model"] in (*MODELS, "other", None), "model")
    check(r["finish_reason"] in (*FINISH, "other", None), "finish")
    code, status = r["http_status"], r["status"]
    if status == "transport_error":
        check(code is None and r["x_request_id_sha256"] is None, "transport")
    else:
        check(code is not None and 100 <= code <= 999, "HTTP")
    if status in ("transport_error", "too_large"):
        check(r["response_bytes"] is None and r["response_sha256"] is None, "discarded response")
    else:
        check(r["response_bytes"] is not None and r["response_sha256"], "response")
    if status in ("http_error", "api_error"):
        check(r["error_code"] in ("2013", "other"), "error code")
    else:
        check(r["error_code"] is None, "unexpected error code")
    if status != "ok":
        check(all(r[k] is None for k in METRICS) and r["logprobs_state"] == "unavailable",
              "unexpected metrics")
        check(status in ("transport_error", "too_large") or
              (status == "http_error" and code != 200) or
              (status in ("api_error", "invalid_response") and code == 200), "failure class")
        return
    check(code == 200 and r["response_bytes"] and r["tool_count"] is not None, "success")
    for key in ("content", "reasoning"):
        check((r[key + "_sha256"] is None) == (r[key + "_chars"] is None), "text metrics")
    group = r["case"][:2]
    for key, applies in (("flag_valid", group in ("P1", "P2", "J1")),
                         ("tool_args_valid", group == "T1"), ("tool_name_valid", group == "T1"),
                         ("probability_valid", True)):
        check((type(r[key]) is bool) if applies else (r[key] is None), "flag")
    check(r["content_chars"] is not None or r["reasoning_chars"] is not None or
          r["tool_count"] or r["finish_reason"] == "length", "message")
    check(not (r["tool_args_valid"] or r["tool_name_valid"]) or r["tool_count"] == 1, "tool count")
    check(not r["flag_valid"] or r["content_chars"], "flag content")
    check(r["logprobs_state"] in ("absent", "null", "present"), "probability")
    if r["logprobs_count"] is not None:
        check(r["logprobs_sha256"] and r["logprobs_state"] == "present", "probability digest")
    else:
        check(r["logprobs_sha256"] is None and r["top_logprobs_count"] is None, "no probabilities")
    check(not r["probability_valid"] or r["logprobs_count"], "empty probabilities")


def verify(path, mode, provider, seal=False):
    check(mode in ("offline", "live") and provider in TARGETS, "input")
    data = read_files(path, seal, prefix="evidence/")
    plan = frozen_plan()
    check(data["plan.json"] == canonical(plan), "plan")
    rows = [json.loads(line) for line in data["samples.jsonl"].splitlines()]
    n = len(plan["requests"])
    check(0 < len(rows) <= n and b"".join(map(canonical, rows)) == data["samples.jsonl"], "rows")
    keep = True
    for r, req in zip(rows, plan["requests"]):
        check(keep, "sample after terminal failure")
        check_row(r, req, mode, provider)
        keep = observed(r)
    check(not keep or len(rows) == n, "missing samples")
    successes = sum(r["status"] == "ok" for r in rows)
    summary = dict(schema=3, mode=mode, provider=provider, planned=n, attempted=len(rows),
                   succeeded=successes, failed=len(rows)-successes, complete=len(rows) == n and keep)
    check(data["summary.json"] == canonical(summary), "summary")
    host, route, _ = TARGETS[provider]
    expected = canonical(dict(schema=3, mode=mode, provider=provider,
                              endpoint="https://" + host + route,
                              files={name: sha(data[name]) for name in FILES}))
    if seal:
        with (path / "manifest.json").open("xb") as out:
            out.write(expected)
    else:
        check(expected == data["manifest.json"], "manifest")
    return rows, summary


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--mode", choices=["offline", "live"], required=True)
    parser.add_argument("--provider", choices=TARGETS, required=True)
    parser.add_argument("--seal", action="store_true")
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    try:
        rows, summary = verify(args.path, args.mode, args.provider, args.seal)
    except (ValueError, TypeError, KeyError, OSError, tarfile.TarError, zlib.error, EOFError, RecursionError):
        print("Evidence validation failed.", file=sys.stderr)
        return 2
    print(json.dumps(summary, sort_keys=True))
    print("HTTP", dict(Counter(r["http_status"] for r in rows)))
    return 0 if args.seal or summary["complete"] else 1


if __name__ == "__main__":
    sys.exit(main())
