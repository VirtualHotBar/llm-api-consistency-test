"""固定配对实验。Python 3.11+，只依赖标准库及同目录的 probe.py。"""
import argparse
import http.client
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import probe

MODELS = ("MiniMax-M3", "minimax-m3", "MiniMax-M4", "minimax-m4")
OPEN = ("D1", "D2", "D3")
D_ARMS = ("m4_default", "m4_low", "m4_high", "m4_max", "m3_default", "m3_low")
P_ARMS = ("m4_plain", "m4_probs", "m4_top5", "m3_top5")
OBSERVED = (400, 422)
METRICS = (
    "request_id_sha256", "response_model", "finish_reason", "content_sha256",
    "content_chars", "reasoning_sha256", "reasoning_chars", "prompt_tokens",
    "completion_tokens", "total_tokens", "reasoning_tokens", "logprobs_count",
    "top_logprobs_count", "logprobs_sha256", "flag_valid",
)


def _order(size):
    # 各题轮转起始臂，48 条版本的第二轮开放题完全逆序。
    d = D_ARMS if size == 48 else ("m4_default", "m4_low", "m4_high", "m3_default")
    step = 2 if size == 48 else 1
    first = [(case, d[(i + j * step) % len(d)], 1)
             for i in range(len(d)) for j, case in enumerate(OPEN)]
    opened = first + ([(c, a, 2) for c, a, _ in reversed(first)] if size == 48 else [])
    p = P_ARMS if size == 48 else P_ARMS[:3]
    rounds = [p, (p[2], p[0], p[3], p[1]), p[::-1]] if size == 48 else [p, p[::-1]]
    probes = [("P1", arm, n) for n, arms in enumerate(rounds, 1) for arm in arms]
    # P1 在首尾和题间穿插。长版在两轮开放题交界处插入 P1，隔开相同请求。
    width = len(opened) // len(probes)
    for i, item in enumerate(probes):
        group = opened[i * width:(i + 1) * width]
        if i < len(probes) // 2 - (1 if size == 48 else 0):
            yield item
            yield from group
        else:
            yield from group
            yield item


def plan(size: int) -> list[tuple[str, str, int, bytes]]:
    if type(size) is not int or size not in (18, 48):
        raise ValueError("size")
    prompts = {}
    for case, (name, expected) in probe.CASES.items():
        raw = (Path(probe.__file__).resolve().parent / name).read_bytes()
        if probe.sha(raw) != expected:
            raise ValueError("case digest")
        prompts[case] = json.loads(raw)["messages"][0]["content"]
    result = []
    for case, arm, rnd in _order(size):
        model, variant = arm.split("_")
        body = dict(model="MiniMax-" + model.upper(), stream=False,
                    max_tokens=256 if case == "P1" else 2048,
                    messages=[{"role": "user", "content": prompts[case]}])
        if case == "P1":
            body["reasoning_effort"] = "low"
            if variant != "plain":
                body["logprobs"] = True
            if variant == "top5":
                body["top_logprobs"] = 5
        elif variant != "default":
            body["reasoning_effort"] = variant
        result.append((case, arm, rnd, probe.encode(body)))
    return result


def plan_record(size):
    requests = [dict(seq=i, case=c, arm=a, round=r, body=json.loads(b),
                     request_sha256=probe.sha(b))
                for i, (c, a, r, b) in enumerate(plan(size), 1)]
    return dict(schema=2, size=size, requests=requests)


def post(body, key):
    # 同 probe.post，额外保留响应头 x-request-id 的摘要。原值不出此函数。
    conn = http.client.HTTPSConnection(probe.HOST, 443, timeout=120)
    try:
        conn.request("POST", probe.ENDPOINT, body, headers={
            "Authorization": "Bearer " + key, "Content-Type": "application/json",
        })
        with conn.getresponse() as response:
            data = response.read(probe.MAX_BYTES + 1)
            if response.length and len(data) <= probe.MAX_BYTES:
                raise http.client.IncompleteRead(data)
            header = response.getheader("x-request-id")
            return response.status, data, probe.sha(header.encode("latin-1")) if header else None
    finally:
        conn.close()


def simulate(request):
    _, data = probe.simulate(request["case"], request["seq"])
    obj = json.loads(data)
    body = request["body"]
    obj["model"] = body["model"]
    choice = obj["choices"][0]
    if "logprobs" not in body:
        choice.pop("logprobs", None)
    elif "top_logprobs" not in body:
        choice["logprobs"]["content"][0]["top_logprobs"] = []
    return 200, probe.encode(obj), None


def sample(mode, request, key):
    body = probe.encode(request["body"])
    if probe.sha(body) != request["request_sha256"]:
        raise ValueError("request digest")
    row = dict.fromkeys(METRICS + ("http_status", "response_sha256", "response_bytes",
                                   "x_request_id_sha256"))
    for field in ("seq", "case", "arm", "round", "request_sha256"):
        row[field] = request[field]
    row.update(schema=2, mode=mode, repeat=request["round"], request_file="plan.json",
               started_at=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
               status="transport_error", logprobs_state="unavailable")
    start = time.monotonic_ns()
    try:
        code, data, header_hash = post(body, key) if mode == "live" else simulate(request)
    except Exception:
        return row  # 异常可能包含服务端原文，禁止输出。
    finally:
        row["elapsed_ms"] = (time.monotonic_ns() - start) // 1_000_000
    row.update(http_status=code, x_request_id_sha256=header_hash)
    if len(data) > probe.MAX_BYTES:
        row["status"] = "too_large"
        return row
    row.update(response_bytes=len(data), response_sha256=probe.sha(data), status="http_error")
    if code == 200:
        try:
            fields = probe.metrics(data, request["case"])
            model = json.loads(data.decode("utf-8")).get("model")
            fields["response_model"] = probe.category(model, MODELS)
            row.update({k: fields[k] for k in METRICS + ("logprobs_state", "status")})
        except (AttributeError, IndexError, KeyError, RecursionError, TypeError, ValueError):
            row["status"] = "invalid_response"
    return row


def run(mode, size, out):
    if mode not in ("offline", "live"):
        raise ValueError("mode")
    experiment = plan_record(size)
    key = None
    if mode == "live":
        key = os.environ.get("SOPHNET_API_KEY", "")
        if not key or not all("!" <= c <= "~" for c in key):
            print("SOPHNET_API_KEY 缺失或格式无效。", file=sys.stderr)
            return 2
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    with (out / "plan.json").open("xb") as f:
        f.write(probe.encode(experiment) + b"\n")
        f.flush()
        os.fsync(f.fileno())
    succeeded = 0
    observed = {code: 0 for code in OBSERVED}
    with (out / "samples.jsonl").open("xb") as f:
        for attempted, request in enumerate(experiment["requests"], 1):
            row = sample(mode, request, key)
            f.write(probe.encode(row) + b"\n")
            f.flush()
            os.fsync(f.fileno())
            if row["status"] == "ok":
                succeeded += 1
            elif row["status"] == "http_error" and row["http_status"] in OBSERVED:
                observed[row["http_status"]] += 1
            else:
                break
    complete = succeeded + sum(observed.values()) == size
    summary = dict(schema=2, mode=mode, planned=size, attempted=attempted, succeeded=succeeded,
                   failed=attempted - succeeded, complete=complete)
    with (out / "summary.json").open("xb") as f:
        f.write(probe.encode(summary) + b"\n")
    print(probe.encode(summary).decode())
    print(f"HTTP 400 × {observed[400]}，HTTP 422 × {observed[422]}。"
          "两者计入 failed 并继续采集。complete 仅表示计划执行完毕。")
    return 0 if complete else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--mode", choices=("offline", "live"), required=True,
                        help="offline 离线模拟，live 真实请求，可能产生费用")
    parser.add_argument("--size", type=int, choices=(18, 48), required=True)
    parser.add_argument("--out", type=Path, required=True, help="新建输出目录")
    args = parser.parse_args(argv)
    try:
        return run(args.mode, args.size, args.out)
    except FileExistsError:
        print("请指定尚不存在的输出目录。", file=sys.stderr)
    except Exception:
        print("执行异常，证据可能不完整。", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
