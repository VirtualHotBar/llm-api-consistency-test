"""Collect one fixed side of the direct Chat comparison. No SDK or third-party code."""
import argparse
from datetime import datetime, timezone
import http.client
import json
import math
import os
from pathlib import Path
import sys
import time

from fingerprint_plan import plan_record
from probe import FINISH, MAX_BYTES, category, encode, sha, token_count

TARGETS = {
    "minimax": ("api.minimax.cn", "/v1/chat/completions", "MINIMAX_API_KEY"),
    "sophnet": ("www.sophnet.com", "/api/open-apis/v1/chat/completions", "SOPHNET_API_KEY"),
}
MODELS = ("MiniMax-M4", "minimax-m4", "MiniMax-M3", "minimax-m3")
PLAN_HASH = "f55bc2c050c470bb11bdda5e09b4f7f4bfc57805f4dd6324d2983107c9a82f95"
METRICS = (
    "request_id_sha256", "response_model", "finish_reason", "content_sha256",
    "content_chars", "reasoning_sha256", "reasoning_chars", "prompt_tokens",
    "completion_tokens", "total_tokens", "reasoning_tokens", "logprobs_count",
    "top_logprobs_count", "logprobs_sha256", "probability_valid", "flag_valid",
    "tool_count", "tool_name_valid", "tool_args_valid",
)


def frozen_plan():
    plan = plan_record()
    if sha(encode(plan) + b"\n") != PLAN_HASH:
        raise ValueError("plan changed")
    return plan


def post(provider, body, key, *, timeout=120):
    # Never accept credentials, hosts, request paths or headers from an input file.
    host, path, _ = TARGETS[provider]
    conn = http.client.HTTPSConnection(host, 443, timeout=timeout)
    try:
        conn.request("POST", path, body, headers={
            "Content-Type": "application/json", "Authorization": "Bearer " + key,
        })
        with conn.getresponse() as response:
            data = response.read(MAX_BYTES + 1)
            if response.length and len(data) <= MAX_BYTES:
                raise http.client.IncompleteRead(data)
            rid = response.getheader("x-request-id")
            return response.status, data, sha(rid.encode("latin-1")) if rid else None
    finally:
        conn.close()


def simulate(req):
    group = req["case"][:2]
    if req["case"] == "D3-M4":
        return 400, encode({"base_resp": {"status_code": 2013}}), None
    msg = {"role": "assistant", "content": "offline"}
    choice = {"finish_reason": "stop", "message": msg}
    if group in ("P1", "P2", "J1"):
        msg["content"] = '{"flag":1}'
    if group in ("P1", "P2"):
        choice["logprobs"] = {"content": [{"logprob": -1, "top_logprobs": [{"logprob": -1}]}]}
    if group == "T1":
        choice["finish_reason"] = "tool_calls"
        msg["content"] = None
        msg["tool_calls"] = [{"type": "function", "function": {
            "name": "record_reading", "arguments": '{"station":"A7","value":17}'}}]
    return 200, encode({"id": "offline-" + str(req["seq"]), "model": req["model"],
                        "choices": [choice], "usage": {"prompt_tokens": 10,
                        "completion_tokens": 5, "total_tokens": 15,
                        "completion_tokens_details": {"reasoning_tokens": 0}}}), None


def error_class(obj):
    if not isinstance(obj, dict):
        return None
    base = obj.get("base_resp")
    error = obj.get("error")
    status = base.get("status_code") if isinstance(base, dict) else None
    if not error and status in (None, 0, "0"):
        return None
    value = error.get("code") if isinstance(error, dict) else None
    # Never publish free-form provider error strings or unknown codes.
    return "2013" if any(str(v) == "2013" for v in (status, value)) else "other"


def strict_object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON member")
    return obj


def valid_flag(content):
    try:
        obj = json.loads(content, object_pairs_hook=strict_object)
    except (ValueError, RecursionError):
        return False
    return obj == {"flag": 1} and type(obj["flag"]) in (int, float)


def valid_args(args):
    if not isinstance(args, str):
        return False
    try:
        obj = json.loads(args, object_pairs_hook=strict_object)
    except (ValueError, RecursionError):
        return False
    return (obj == {"station": "A7", "value": 17}
            and type(obj["value"]) is int)


def metrics(obj, group):
    choice = obj["choices"][0]
    msg = choice["message"]
    content = msg.get("content")
    reasoning = msg.get("reasoning_content")
    calls = msg.get("tool_calls") or []
    if not isinstance(calls, list) or (content is not None and not isinstance(content, str)):
        raise ValueError("message")
    if content is None and not calls and not isinstance(reasoning, str) and choice.get("finish_reason") != "length":
        raise ValueError("no message content")
    tool = calls[0] if len(calls) == 1 and isinstance(calls[0], dict) else {}
    fn = tool.get("function")
    fn = fn if isinstance(fn, dict) else {}
    usage = obj.get("usage")
    usage = usage if isinstance(usage, dict) else {}
    details = usage.get("completion_tokens_details")
    details = details if isinstance(details, dict) else {}
    probs = choice.get("logprobs")
    entries = probs.get("content") if isinstance(probs, dict) else None
    valid = False
    count = top_count = digest = None
    if isinstance(entries, list):
        count = len(entries)
        digest = sha(encode(entries))
        valid = bool(entries) and all(
            isinstance(t, dict) and type(t.get("logprob")) in (int, float)
            and math.isfinite(t["logprob"]) and t["logprob"] <= 0 for t in entries)
        if all(isinstance(t, dict) and isinstance(t.get("top_logprobs"), list) for t in entries):
            top_count = sum(len(t["top_logprobs"]) for t in entries)
    out = dict(
        response_model=category(obj.get("model"), MODELS),
        finish_reason=category(choice.get("finish_reason"), FINISH),
        prompt_tokens=token_count(usage.get("prompt_tokens")),
        completion_tokens=token_count(usage.get("completion_tokens")),
        total_tokens=token_count(usage.get("total_tokens")),
        reasoning_tokens=token_count(details.get("reasoning_tokens")),
        logprobs_state="absent" if "logprobs" not in choice else "null" if probs is None else "present",
        logprobs_count=count, top_logprobs_count=top_count, logprobs_sha256=digest,
        probability_valid=valid,
        flag_valid=valid_flag(content or "") if group in ("P1", "P2", "J1") else None,
        tool_count=len(calls),
        tool_name_valid=(tool.get("type") == "function" and fn.get("name") == "record_reading")
        if group == "T1" else None,
        tool_args_valid=valid_args(fn.get("arguments")) if group == "T1" else None,
    )
    for field, value in (("request_id", obj.get("id")), ("content", content), ("reasoning", reasoning)):
        out[field + "_sha256"] = sha(value.encode()) if isinstance(value, str) else None
        if field != "request_id":
            out[field + "_chars"] = len(value) if isinstance(value, str) else None
    return out


def sample(mode, provider, req, key):
    body = encode(req["body"])
    if sha(body) != req["request_sha256"]:
        raise ValueError("body digest")
    r = dict.fromkeys(METRICS + ("http_status", "response_sha256", "response_bytes",
                                  "x_request_id_sha256", "error_code"))
    r.update({k: req[k] for k in ("case", "seq", "model", "request_sha256")})
    r.update(mode=mode, provider=provider, schema=3, status="transport_error",
             logprobs_state="unavailable", started_at=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"))
    start = time.monotonic_ns()
    try:
        code, data, rid = post(provider, body, key) if mode == "live" else simulate(req)
    except Exception:
        return r
    finally:
        r["elapsed_ms"] = (time.monotonic_ns() - start) // 1_000_000
    r.update(http_status=code, x_request_id_sha256=rid)
    if len(data) > MAX_BYTES:
        r["status"] = "too_large"
        return r
    r.update(response_bytes=len(data), response_sha256=sha(data), error_code="other" if code != 200 else None,
             status="http_error" if code != 200 else "invalid_response")
    try:
        obj = json.loads(data.decode("utf-8"))
        err = error_class(obj)
        if code != 200:
            r["error_code"] = err or "other"
        elif err:
            r.update(status="api_error", error_code=err)
        else:
            r.update(metrics(obj, req["case"][:2]))
            r["status"] = "ok"
    except (AttributeError, IndexError, KeyError, RecursionError, TypeError, ValueError, OverflowError):
        pass
    return r


def observed(row):
    return (row["status"] == "ok" or
            (row["status"] == "http_error" and row["http_status"] in (400, 422)) or
            (row["status"] == "api_error" and row["error_code"] == "2013"))


def run(mode, provider, out):
    if mode not in ("live", "offline") or provider not in TARGETS:
        raise ValueError("mode or provider")
    plan = frozen_plan()
    key = None
    if mode == "live":
        key = os.getenv(TARGETS[provider][2], "")
        if not key or not all("!" <= c <= "~" for c in key):
            return 2
        if any(os.getenv(env) for k, (_, _, env) in TARGETS.items() if k != provider):
            return 2
    out.mkdir(parents=True, mode=0o700, exist_ok=False)
    (out / "plan.json").write_bytes(encode(plan) + b"\n")
    succeeded = 0
    with (out / "samples.jsonl").open("xb") as f:
        for n, req in enumerate(plan["requests"], 1):
            row = sample(mode, provider, req, key)
            f.write(encode(row) + b"\n")
            f.flush()
            os.fsync(f.fileno())
            succeeded += int(row["status"] == "ok")
            if not observed(row):
                break
    summary = dict(schema=3, mode=mode, provider=provider, planned=len(plan["requests"]),
                   attempted=n, succeeded=succeeded, failed=n-succeeded,
                   complete=n == len(plan["requests"]) and observed(row))
    (out / "summary.json").write_bytes(encode(summary) + b"\n")
    print(encode(summary).decode())
    return 0 if summary["complete"] else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--mode", choices=["offline", "live"], required=True)
    parser.add_argument("--provider", choices=TARGETS, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        return run(args.mode, args.provider, args.out)
    except Exception:
        print("Could not collect the fixed plan.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
