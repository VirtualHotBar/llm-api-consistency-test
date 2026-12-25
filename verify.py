"""Validate the public evidence schema and its file digests. No network access."""
import argparse
import datetime
import hashlib
import json
import re
import stat
import statistics
import sys
import tarfile
from pathlib import Path

from probe import CASES, FINISH, MAX_BYTES, ORDER

HASH = re.compile(r"[0-9a-f]{64}")
DIGESTS = {"request_sha256", "response_sha256", "request_id_sha256", "content_sha256",
           "reasoning_sha256", "logprobs_sha256"}
COUNTS = {"elapsed_ms", "response_bytes", "http_status", "content_chars", "reasoning_chars",
          "prompt_tokens", "completion_tokens", "total_tokens", "reasoning_tokens",
          "logprobs_count", "top_logprobs_count"}
FIELDS = DIGESTS | COUNTS | {"case", "repeat", "request_file", "schema", "mode", "seq",
                           "started_at", "status", "logprobs_state", "response_model",
                           "finish_reason", "flag_valid"}
FILES = {"samples.jsonl", "summary.json"} | {v[0] for v in CASES.values()}
LIMIT = 128 * 1024


def check(ok, label):
    if not ok:
        raise ValueError(label)


def canonical(obj):
    return (json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"),
                       allow_nan=False) + "\n").encode()


def unpack(path, seal):
    names = FILES if seal else FILES | {"manifest.json"}
    data = {}
    if path.is_dir() and not path.is_symlink():
        check({p.relative_to(path).as_posix() for p in path.rglob("*")} == names | {"cases"},
              "directory whitelist")
        check(not (path / "cases").is_symlink(), "linked cases")
        for name in names:
            p = path / name
            info = p.lstat()
            check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and 0 < info.st_size <= LIMIT,
                  "unexpected file")
            data[name] = p.read_bytes()
    else:
        check(not seal and path.is_file() and path.stat().st_size <= 2 * LIMIT, "archive required")
        # Read the seven expected regular files in memory without extracting paths.
        with tarfile.open(path, "r:gz") as archive:
            for entry in archive:
                name = entry.name.removeprefix("evidence/")
                check(entry.name == "evidence/" + name and name in names and name not in data
                      and entry.isfile() and 0 < entry.size <= LIMIT, "unexpected archive member")
                data[name] = archive.extractfile(entry).read()
        check(set(data) == names, "missing archive members")
    return data


def validate(data, mode):
    check(mode in ("live", "offline"), "mode")
    for name, digest in CASES.values():
        check(hashlib.sha256(data[name]).hexdigest() == digest, "input digest")
    rows = [json.loads(line) for line in data["samples.jsonl"].splitlines()]
    check(0 < len(rows) <= len(ORDER), "sample count")
    check(b"".join(canonical(r) for r in rows) == data["samples.jsonl"], "record encoding")
    for seq, r in enumerate(rows, 1):
        key = ORDER[seq - 1]
        check(type(r) is dict and set(r) == FIELDS, "unexpected fields")
        for field, n in (("seq", seq), ("repeat", ORDER[:seq].count(key)), ("schema", 1)):
            check(type(r[field]) is int and r[field] == n, "sequence")
        check(r["case"] == key and r["mode"] == mode and
              (r["request_file"], r["request_sha256"]) == CASES[key], "case mismatch")
        check(re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z", r["started_at"]),
              "timestamp format")
        datetime.datetime.fromisoformat(r["started_at"])
        for f in DIGESTS:
            check(r[f] is None or HASH.fullmatch(r[f]), "digest encoding")
        for f in COUNTS:
            check(r[f] is None or (type(r[f]) is int and 0 <= r[f] < 2**31), "invalid count")
        check(r["elapsed_ms"] is not None and (r["response_bytes"] or 0) <= MAX_BYTES, "limits")
        check(r["flag_valid"] is None or type(r["flag_valid"]) is bool, "flag")
        check(r["response_model"] in ("MiniMax-M4", "minimax-m4", "other", None), "model")
        check(r["finish_reason"] in (*FINISH, "other", None), "finish")
        check(r["logprobs_state"] in ("absent", "null", "present", "unavailable"), "probability")
        s = r["status"]
        check(s in ("ok", "http_error", "transport_error", "invalid_response", "too_large"),
              "unknown status")
        if s == "ok":
            check(r["http_status"] == 200 and r["content_sha256"] and r["response_sha256"] and
                  r["response_bytes"] and r["content_chars"] is not None and
                  r["logprobs_state"] != "unavailable", "inconsistent success")
        else:
            check(seq == len(rows) and r["logprobs_state"] == "unavailable", "failure boundary")
            if s == "transport_error":
                check(r["http_status"] is None, "transport status")
            if s == "http_error":
                check(r["http_status"] not in (None, 200), "HTTP status")
            if s == "invalid_response":
                check(r["http_status"] == 200, "invalid response status")
    success = sum(r["status"] == "ok" for r in rows)
    check(success == len(ORDER) or rows[-1]["status"] != "ok", "unexplained truncation")
    summary = dict(schema=1, mode=mode, planned=len(ORDER), attempted=len(rows), succeeded=success,
                   failed=len(rows) - success, complete=success == len(ORDER))
    check(data["summary.json"] == canonical(summary), "summary mismatch")
    return rows, summary


def verify(path, mode, seal=False):
    data = unpack(path, seal)
    rows, summary = validate(data, mode)
    manifest = canonical(dict(schema=1, mode=mode,
                         files={n: hashlib.sha256(data[n]).hexdigest() for n in FILES}))
    if seal:
        with (path / "manifest.json").open("xb") as f:
            f.write(manifest)
    else:
        check(data["manifest.json"] == manifest, "manifest mismatch")
    return rows, summary


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("path", type=Path, help="evidence/ or evidence.tar.gz")
    parser.add_argument("--seal", action="store_true", help="add manifest to a fresh directory")
    parser.add_argument("--mode", required=True, choices=["offline", "live"])
    args = parser.parse_args()
    try:
        rows, summary = verify(args.path, args.mode, args.seal)
    except (ValueError, TypeError, KeyError, OSError, tarfile.TarError, EOFError, RecursionError):
        print("Evidence validation failed.", file=sys.stderr)
        return 2
    print("Integrity OK. This checks consistency only. Verify the GitHub attestation separately.")
    print(json.dumps(summary, sort_keys=True))
    for case in ["D1", "D2", "D3", "P1"]:
        ok = [x for x in rows if x["case"] == case and x["status"] == "ok"]
        nums = [x["reasoning_tokens"] for x in ok if x["reasoning_tokens"] is not None]
        print(case, "ok", len(ok), "reasoning", nums, "median",
              statistics.median(nums) if nums else "unavailable",
              "logprobs", [x["logprobs_state"] for x in ok])
    return 0 if summary["complete"] or args.seal else 1


if __name__ == "__main__":
    sys.exit(main())
