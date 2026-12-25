"""Check the fixed paired sampling plan and the redacted evidence, offline."""

import argparse
from collections import Counter
from datetime import datetime
import gzip
import io
import json
import zlib
import re
from pathlib import Path
import stat
from statistics import median
import sys
import tarfile

from paired import plan_record, MODELS, OBSERVED, METRICS
from probe import sha, MAX_BYTES, FINISH
from verify import check, canonical, FIELDS, COUNTS, HASH, DIGESTS, LIMIT

PLAN_HASH = {
    18: "b871cea4b233a5bbce4ee96d7e5abfa2cb149987c4e1b6de941484f811952e5b",
    48: "155871ab94aa2c2c29f93862d89efd586fbcb8bf02dadd5e0efca963d53bec93",
}
FILES = {"plan.json", "samples.jsonl", "summary.json"}
KEYS = FIELDS | {"x_request_id_sha256", "arm", "round"}


def read_files(path, seal, prefix="paired-evidence/"):
    names = FILES if seal else FILES | {"manifest.json"}
    data = {}
    if path.is_dir() and not path.is_symlink():
        check({p.name for p in path.iterdir()} == names, "file list")
        for name in names:
            p = path / name
            info = p.lstat()
            check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and
                  0 < info.st_size <= LIMIT, "file")
            data[name] = p.read_bytes()
    else:
        check(not seal and path.is_file() and path.stat().st_size <= LIMIT * 2, "archive")
        # Read the bounded gzip stream to EOF to check the trailer and CRC.
        with gzip.open(path, "rb") as f:
            raw = f.read(5 * LIMIT + 1)
        check(len(raw) <= 5 * LIMIT, "archive expanded beyond limit")
        with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as tar:
            for entry in tar:
                name = entry.name.removeprefix(prefix)
                check(entry.name == prefix + name and name in names
                      and name not in data and entry.isfile() and 0 < entry.size <= LIMIT, "member")
                data[name] = tar.extractfile(entry).read()
        check(set(data) == names, "incomplete archive")
    return data


def check_row(r, expected, mode):
    check(type(r) is dict and set(r) == KEYS, "fields")
    fixed = {k: expected[k] for k in ("seq", "case", "arm", "round", "request_sha256")}
    fixed.update(mode=mode, schema=2, request_file="plan.json", repeat=expected["round"])
    check(canonical({k: r[k] for k in fixed}) == canonical(fixed), "plan mismatch")
    check(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z",
                       r["started_at"]), "time")
    datetime.fromisoformat(r["started_at"])
    for k in DIGESTS | {"x_request_id_sha256"}:
        check(r[k] is None or HASH.fullmatch(r[k]), "hash")
    for k in COUNTS:
        check(r[k] is None or (type(r[k]) is int and 0 <= r[k] < 2**31), "count")
    check(r["elapsed_ms"] is not None and (r["response_bytes"] or 0) <= MAX_BYTES, "limits")
    check(r["flag_valid"] is None or (type(r["flag_valid"]) is bool and r["case"] == "P1"), "flag")
    check(r["response_model"] in (*MODELS, "other", None), "model")
    check(r["finish_reason"] in (*FINISH, "other", None), "finish")
    code, status = r["http_status"], r["status"]
    if status == "transport_error":
        check(code is None and r["x_request_id_sha256"] is None, "transport")
    else:
        check(code is not None and 100 <= code <= 999, "HTTP")
    if status in ("transport_error", "too_large"):
        check(r["response_bytes"] is None and r["response_sha256"] is None, "missing response")
    else:
        check(r["response_sha256"] and r["response_bytes"] is not None, "response")
    if status == "ok":
        check(code == 200 and r["response_bytes"] and r["content_sha256"] and r["content_chars"] is not None and
              r["logprobs_state"] in ("present", "null", "absent"), "success")
        check((r["case"] == "P1") == (r["flag_valid"] is not None), "flag presence")
        check((r["reasoning_chars"] is None) == (r["reasoning_sha256"] is None), "reasoning")
        has_count = r["logprobs_count"] is not None
        check(has_count == (r["logprobs_sha256"] is not None) and
              (has_count or r["top_logprobs_count"] is None) and
              (r["logprobs_state"] == "present" or not has_count), "probability count")
    else:
        check(all(r[k] is None for k in METRICS), "error metrics")
        check(r["logprobs_state"] == "unavailable" and
              (status in ("transport_error", "too_large") or
               (status == "http_error" and code != 200) or
               (status == "invalid_response" and code == 200)), "failure")
    return status == "ok" or (status == "http_error" and code in OBSERVED)


def verify(path, mode, size, seal=False):
    check(mode in ("offline", "live") and size in PLAN_HASH, "mode/size")
    data = read_files(path, seal)
    plan = plan_record(size)
    check(sha(data["plan.json"]) == PLAN_HASH[size] and
          data["plan.json"] == canonical(plan), "plan digest")
    rows = [json.loads(line) for line in data["samples.jsonl"].splitlines()]
    check(0 < len(rows) <= size and
          b"".join(map(canonical, rows)) == data["samples.jsonl"], "samples")
    keep = True
    for row, expected in zip(rows, plan["requests"]):
        check(keep, "sample after failure")
        keep = check_row(row, expected, mode)
    check(len(rows) == size or not keep, "unexplained truncation")
    count = sum(r["status"] == "ok" for r in rows)
    summary = dict(schema=2, mode=mode, planned=size, attempted=len(rows), succeeded=count,
                   failed=len(rows)-count, complete=len(rows) == size and keep)
    check(data["summary.json"] == canonical(summary), "summary")
    manifest = canonical(dict(schema=2, mode=mode, size=size,
                              files={n: sha(data[n]) for n in FILES}))
    if seal:
        with (path / "manifest.json").open("xb") as f:
            f.write(manifest)
    else:
        check(data["manifest.json"] == manifest, "manifest")
    return rows, summary


def describe(rows):
    for case, arm in sorted({(r["case"], r["arm"]) for r in rows}):
        group = [r for r in rows if (r["case"], r["arm"]) == (case, arm)]
        ok = [r for r in group if r["status"] == "ok"]
        nums = [r["reasoning_tokens"] for r in ok if r["reasoning_tokens"] is not None]
        print(case, arm, "HTTP", dict(Counter(r["http_status"] for r in group)),
              "reasoning", nums, "median", median(nums) if nums else "unknown",
              "finishes", [r["finish_reason"] for r in ok],
              "logprobs", [r["logprobs_state"] for r in ok])


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("path", type=Path)
    parser.add_argument("--mode", choices=["offline", "live"], required=True)
    parser.add_argument("--size", type=int, choices=[18, 48], required=True)
    parser.add_argument("--seal", action="store_true")
    args = parser.parse_args()
    try:
        rows, summary = verify(args.path, args.mode, args.size, args.seal)
    except (ValueError, TypeError, KeyError, OSError, tarfile.TarError, zlib.error, EOFError, RecursionError):
        print("Paired evidence verification failed.", file=sys.stderr)
        return 2
    print("Manifest checked. Verify the signed provenance separately.")
    print(json.dumps(summary, sort_keys=True))
    describe(rows)
    return 0 if args.seal or summary["complete"] else 1


if __name__ == "__main__":
    sys.exit(main())
