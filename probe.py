"""Python 3.11+，仅依赖标准库。默认不运行，需明确指定模式。"""

import argparse
import hashlib
import http.client
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HOST = "www.sophnet.com"
ENDPOINT = "/api/open-apis/v1/chat/completions"
MAX_BYTES = 4 * 1024 * 1024
CASES = {
    "P1": ("cases/chatprob-p1.json", "c4dfa3c961862c65b66e9addadd82d7b71f03c646e45e14fabba32cb0e6adb9f"),
    "D1": ("cases/chat-d1.json", "f05c1f67ab4e3c20a33244495783f64b53ca80cb7cbb61ab5b7529825ba7c080"),
    "D2": ("cases/chat-d2.json", "d9e2fd157d0a8193be002dd42093f2af63c08b2a2fd31fb9224b92dba97e7a14"),
    "D3": ("cases/chat-d3.json", "97fb4eff99c4cc7fd30d6093840c2fe45833c02c6f37b928d5fb793456cbf9e8"),
}
ORDER = ("P1",) + ("D1", "D2", "D3") * 5 + ("P1", "P1")
FINISH = ("stop", "length", "content_filter", "tool_calls", "function_call")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def post(body, key):
    # 直连固定主机，使用标准 TLS 验证。单次 POST，不读代理、不重试、不跟随跳转。
    conn = http.client.HTTPSConnection(HOST, 443, timeout=120)
    try:
        conn.request("POST", ENDPOINT, body, headers={
            "Authorization": "Bearer " + key, "Content-Type": "application/json",
        })
        with conn.getresponse() as response:
            data = response.read(MAX_BYTES + 1)
            if response.length and len(data) <= MAX_BYTES:
                raise http.client.IncompleteRead(data)
            return response.status, data
    finally:
        conn.close()


def simulate(case, seq):
    # 固定合成响应，离线仅验证记录流程。完全不使用网络或密钥。
    message = {"content": '{"flag":1}' if case == "P1" else "offline " + case,
               "reasoning_content": "offline"}
    choice = {"message": message, "finish_reason": "stop"}
    if case == "P1":
        choice["logprobs"] = {"content": [{"token": "{", "logprob": -0.1,
                                          "top_logprobs": [{"token": "{", "logprob": -0.1}]}]}
    return 200, encode({"model": "minimax-m4", "id": "offline-" + str(seq), "choices": [choice],
                        "usage": {"prompt_tokens": 10, "completion_tokens": 6, "total_tokens": 16,
                                  "completion_tokens_details": {"reasoning_tokens": 2}}})


def category(value, allowed):
    if value is None:
        return None
    return value if value in allowed else "other"


def token_count(value):
    return value if type(value) is int and 0 <= value <= 2**31 - 1 else None


def valid_flag(content):
    try:
        obj = json.loads(content)
        return (type(obj) is dict and list(obj) == ["flag"]
                and type(obj["flag"]) in (int, float) and obj["flag"] == 1)
    except (ValueError, RecursionError):
        return False


def metrics(data, case):
    obj = json.loads(data.decode("utf-8"))
    choice = obj["choices"][0]
    message = choice["message"]
    content = message["content"]
    if not isinstance(content, str) or obj.get("error") is not None:
        raise ValueError
    reasoning = message.get("reasoning_content")
    request_id = obj.get("id")
    usage = obj.get("usage")
    usage = usage if isinstance(usage, dict) else {}
    details = usage.get("completion_tokens_details")
    details = details if isinstance(details, dict) else {}
    probs = choice.get("logprobs")
    state = "absent" if "logprobs" not in choice else "null" if probs is None else "present"
    entries = probs.get("content") if isinstance(probs, dict) else None
    count = top_count = probs_hash = None
    if isinstance(entries, list):
        count = len(entries)
        probs_hash = sha(encode(entries))
        if all(isinstance(e, dict) and isinstance(e.get("top_logprobs"), list) for e in entries):
            top_count = sum(len(e["top_logprobs"]) for e in entries)
    return {
        "status": "ok",
        "request_id_sha256": sha(request_id.encode()) if isinstance(request_id, str) else None,
        "response_model": category(obj.get("model"), ("MiniMax-M4", "minimax-m4")),
        "finish_reason": category(choice.get("finish_reason"), FINISH),
        "content_sha256": sha(content.encode()),
        "content_chars": len(content),
        "reasoning_sha256": sha(reasoning.encode()) if isinstance(reasoning, str) else None,
        "reasoning_chars": len(reasoning) if isinstance(reasoning, str) else None,
        "prompt_tokens": token_count(usage.get("prompt_tokens")),
        "completion_tokens": token_count(usage.get("completion_tokens")),
        "total_tokens": token_count(usage.get("total_tokens")),
        "reasoning_tokens": token_count(details.get("reasoning_tokens")),
        "logprobs_state": state,
        "logprobs_count": count,
        "top_logprobs_count": top_count,
        "logprobs_sha256": probs_hash,
        "flag_valid": valid_flag(content) if case == "P1" else None,
    }


def sample(mode, seq, case, repeat, body, key):
    row = dict.fromkeys((
        "http_status", "response_sha256", "response_bytes", "request_id_sha256", "response_model",
        "finish_reason", "content_sha256", "content_chars", "reasoning_sha256", "reasoning_chars",
        "prompt_tokens", "completion_tokens", "total_tokens", "reasoning_tokens",
        "logprobs_count", "top_logprobs_count", "logprobs_sha256", "flag_valid",
    ))
    row.update(schema=1, mode=mode, seq=seq, case=case, repeat=repeat, request_file=CASES[case][0],
               request_sha256=sha(body), started_at=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
               status="transport_error", logprobs_state="unavailable")
    start = time.monotonic_ns()
    try:
        code, data = post(body, key) if mode == "live" else simulate(case, seq)
    except Exception:
        # 网络和解析异常可能含服务端原文，绝不打印或存储异常对象。
        return row
    finally:
        row["elapsed_ms"] = (time.monotonic_ns() - start) // 1_000_000
    row["http_status"] = code
    if len(data) > MAX_BYTES:
        row["status"] = "too_large"
        return row
    row.update(response_bytes=len(data), response_sha256=sha(data), status="http_error")
    if code == 200:
        try:
            row.update(metrics(data, case))
        except (AttributeError, IndexError, KeyError, RecursionError, TypeError, ValueError):
            row["status"] = "invalid_response"
    return row


def run(mode, out):
    key = None
    if mode == "live":
        key = os.environ.get("SOPHNET_API_KEY", "")
        if not key or not all("!" <= c <= "~" for c in key):
            print("SOPHNET_API_KEY 缺失或格式无效。", file=sys.stderr)
            return 2
    inputs = {}
    for case, (path, expected) in CASES.items():
        body = (Path(__file__).resolve().parent / path).read_bytes()
        if sha(body) != expected:
            print("请求体校验失败。", file=sys.stderr)
            return 2
        inputs[case] = body
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    (out / "cases").mkdir(mode=0o700)
    for case, body in inputs.items():
        (out / CASES[case][0]).write_bytes(body)
    succeeded = 0
    with (out / "samples.jsonl").open("xb") as samples:
        for seq, case in enumerate(ORDER, 1):
            row = sample(mode, seq, case, ORDER[:seq].count(case), inputs[case], key)
            samples.write(encode(row) + b"\n")
            samples.flush()
            os.fsync(samples.fileno())
            if row["status"] != "ok":
                break
            succeeded += 1
    complete = succeeded == len(ORDER)
    summary = dict(schema=1, mode=mode, planned=len(ORDER), attempted=seq, succeeded=succeeded,
                   failed=seq - succeeded, complete=complete)
    (out / "summary.json").write_bytes(encode(summary) + b"\n")
    print(encode(summary).decode())
    return 0 if complete else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--offline", dest="mode", action="store_const", const="offline", help="离线模拟")
    modes.add_argument("--live", dest="mode", action="store_const", const="live", help="真实请求，可能产生费用")
    parser.add_argument("--out", required=True, type=Path, help="新输出目录")
    args = parser.parse_args()
    try:
        return run(args.mode, args.out)
    except FileExistsError:
        print("请指定尚不存在的输出目录。", file=sys.stderr)
    except Exception:
        print("执行异常，证据可能不完整。", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
