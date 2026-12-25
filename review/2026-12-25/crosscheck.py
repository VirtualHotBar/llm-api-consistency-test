"""Offline cross-check of the two public 2026-12-25 samples. Python 3.9+.

Usage: python3 crosscheck.py HISTORY_DIR evidence.tar.gz evidence.sigstore.json
Writes Markdown to stdout. Does not extract files, execute archive code or verify
signer identity. Pins identify the specific inputs, not an external trust root.
"""
from base64 import b64decode
from datetime import datetime, timedelta
from hashlib import sha256
from io import BytesIO
from itertools import combinations, product
import json
from pathlib import Path
import re
from statistics import median
import sys
import tarfile


CASES = {"D1": ("chat-d1.json", 202), "D2": ("chat-d2.json", 210),
         "D3": ("chat-d3.json", 211), "P1": ("chatprob-p1.json", 213)}
SUMS_PIN = "dbd6cba9da0e01f3ee70944065b5192885a7e9e7a3e32c8c0eb1ae774a4350db"
TAR_PIN = "8610133c8e36901689d02a3da8f50330d483be78a048a9e69be1fac02c5b4339"
BUNDLE_PIN = "1c07db7adf81035ee09849bc4c69d8c340d34cb3cfb37ceed95cbc4caf82604d"


def check(ok, label):
    if not ok:
        raise ValueError("Mismatch: " + label)


def digest(data):
    return sha256(data).hexdigest()


def read_sources(history, archive, bundle):
    sums = (history / "SHA256SUMS").read_bytes()
    check(digest(sums) == SUMS_PIN, "historical manifest pin")
    old = {}
    for entry in sums.decode().splitlines():
        h, path = entry.split("  ./")
        data = (history / path).read_bytes()
        check(path not in old and digest(data) == h, "history " + path)
        old[path] = data

    raw, attestation = archive.read_bytes(), bundle.read_bytes()
    check(digest(raw) == TAR_PIN, "archive pin")
    check(digest(attestation) == BUNDLE_PIN, "bundle pin")
    envelope = json.loads(attestation)["dsseEnvelope"]
    statement = json.loads(b64decode(envelope["payload"], validate=True))
    check(envelope["payloadType"] == "application/vnd.in-toto+json"
          and statement["_type"] == "https://in-toto.io/Statement/v1"
          and statement["predicateType"] == "https://slsa.dev/provenance/v1"
          and statement["subject"] == [{"name": "evidence.tar.gz",
                                         "digest": {"sha256": digest(raw)}}], "subject")
    expected = {"samples.jsonl", "summary.json", "manifest.json"} | {
        "cases/" + f for f, _ in CASES.values()}
    new = {}
    with tarfile.open(mode="r:gz", fileobj=BytesIO(raw)) as tar:
        for m in tar:
            path = m.name.removeprefix("evidence/")
            check(m.isfile() and m.name == "evidence/" + path
                  and path in expected and path not in new, "archive members")
            new[path] = tar.extractfile(m).read()
    check(set(new) == expected, "archive completeness")
    manifest = json.loads(new.pop("manifest.json"))
    check(manifest == {"schema": 1, "mode": "live", "files":
                       {p: digest(b) for p, b in new.items()}}, "live manifest")
    check(json.loads(new["summary.json"]) == {"schema": 1, "mode": "live",
          "complete": True, "planned": 18, "attempted": 18, "failed": 0,
          "succeeded": 18}, "summary")
    return old, new


def check_rows(old, new):
    for case, (f, _) in CASES.items():
        check(old["inputs/" + f] == new["cases/" + f], case + " request bytes")
        req = json.loads(new["cases/" + f])
        settings = {k: v for k, v in req.items() if k != "messages"}
        expected = {"model": "minimax-m4", "stream": False, "max_tokens": 4096}
        if case == "P1":
            expected.update(max_tokens=256, logprobs=True, top_logprobs=5,
                            reasoning_effort="low")
        check(settings == expected, case + " body parameters")

    batches = []
    for live, (files, name) in enumerate(((old, "historical.jsonl"), (new, "samples.jsonl"))):
        batch = list(map(json.loads, files[name].splitlines()))
        check(len(batch) == 18 and [r["case"] for r in batch] ==
              ["P1"] + ["D1", "D2", "D3"] * 5 + ["P1", "P1"], name + " order")
        for c in CASES:
            repeats = [r["repeat"] for r in batch if r["case"] == c]
            check(repeats == list(range(1, 4 if c == "P1" else 6)), name + " repeats")
        for line, r in enumerate(batch, 1):
            tag = f"{name}:{line}"
            f, prompt = CASES[r["case"]]
            path = ("cases/" if live else "inputs/") + f
            check(r["request_file" if live else "input_file"] == path
                  and r["request_sha256"] == digest(files[path]), tag + " input")
            check(r["http_status" if live else "status"] == 200 and
                  r["finish_reason"] == "stop" and r["response_model"] == "MiniMax-M4"
                  and r["prompt_tokens"] == prompt and r["elapsed_ms"] > 0
                  and 0 <= r["reasoning_tokens"] <= r["completion_tokens"]
                  <= json.loads(files[path])["max_tokens"], tag + " counts")
            if live:
                check(r["status"] == "ok" and r["mode"] == "live" and r["seq"] == line
                      and r["total_tokens"] == prompt + r["completion_tokens"], tag + " total")
            r["content"] = r["content_sha256" if live else "output_sha256"]
            r["id_digest"] = r["request_id_sha256" if live else "x_request_id_sha256"]
            for key in ("response_sha256", "content", "id_digest"):
                check(re.fullmatch("[a-f0-9]{64}", r[key]), tag + " " + key)
            if r["case"] == "P1":
                check(r["logprobs_state"] == "null" and
                      r["content"] == digest(b'{"flag":1}'), tag + " P1")
                if live:
                    check(r["flag_valid"] is True and r["content_chars"] == 10 and
                          all(r[k] is None for k in ("logprobs_count", "top_logprobs_count",
                                                     "logprobs_sha256")), tag + " P1 fields")
            t = datetime.fromisoformat(r["started_at" if live else "time_utc"].replace("Z", "+00:00"))
            duration = timedelta(milliseconds=r["elapsed_ms"])
            r["interval"] = (t, t + duration) if live else (t - duration, t)
        batches.append(batch)
    both = batches[0] + batches[1]
    check(len({r["response_sha256"] for r in both}) == 36, "response uniqueness")
    for batch in batches:
        check(len({r["id_digest"] for r in batch}) == 18, "identifier uniqueness")
    check(len({r["content"] for r in both if r["case"] != "P1"}) == 30, "D contents")
    return batches


def overlaps(batch):
    intervals = [r["interval"] for r in batch]
    return sum(max(a, c) < min(b, d) for (a, b), (c, d) in combinations(intervals, 2))


def values(batch, case):
    return [r["reasoning_tokens"] for r in batch if r["case"].startswith(case)]


def describe(v):
    return f"{median(v):g}（{min(v)}–{max(v)}）"


def report(old, new, batches):
    a, b = batches
    print("# 2026-12-25 两批公开调用的离线复算\n")
    print(f"历史清单 {len(old)}/{len(old)} 项、公开运行清单 {len(new)}/{len(new)} 项通过 SHA-256 复核。"
          "归档摘要匹配 Sigstore 文件中声明的 subject。本脚本没有验证签名或时间戳。\n")
    print("两批各 18 条，四个请求体逐字节相同，36/36 条请求摘要匹配相应文件。"
          "请求模型均为 `minimax-m4`，响应记录均为 `MiniMax-M4`、HTTP 200、`stop`。"
          "题内 prompt_tokens 固定，依次为 D1 202、D2 210、D3 211、P1 213。"
          "公开运行 18/18 条满足 total_tokens = prompt_tokens + completion_tokens。\n")
    print("36 条完整响应摘要互异。两批各自的 18 个标识摘要均不重复。本地取响应头 x-request-id，公开运行取 JSON 顶层 id，两种标识不可直接等同。30 条 D 正文摘要互异。"
          "P1 六条正文摘要均等于候选字节串 `{\"flag\":1}`（UTF-8，无换行）的 SHA-256。"
          "六条 P1 请求均包含 `logprobs=true`、`top_logprobs=5`、`reasoning_effort=low`，"
          "记录的 logprobs_state 均为字符串 `null`。只有这六条显式请求概率。\n")
    print("## 各题 reasoning_tokens\n")
    print("下表按重复序号列出每次计数，随后给出中位数和取值范围。"
          "两份 JSONL 的行号相同。\n")
    print("|题目|行号|本地|Actions 实测|合并中位数（最小–最大）|")
    print("|---|---|---|---|---|")
    for c in CASES:
        x, y = values(a, c), values(b, c)
        lines = ", ".join(str(n) for n, r in enumerate(a, 1) if r["case"] == c)
        print(f"|{c}|{lines}|{x} {describe(x)}|{y} {describe(y)}|{describe(x+y)}|")
    x, y = values(a, "D"), values(b, "D")
    print(f"|D 合计|2–16|{describe(x)}|{describe(y)}|{describe(x+y)}|\n")
    d3a, d3b = values(a, "D3"), values(b, "D3")
    delta = sum(y) - sum(x)
    delta3 = sum(d3b) - sum(d3a)
    print(f"两批 D 题思考 token 总计从 {sum(x)} 变为 {sum(y)}（{delta:+}）。"
          f"D3 从 {sum(d3a)} 变为 {sum(d3b)}（{delta3:+}），D1 与 D2 合计变化 {delta-delta3:+}。"
          f"两批 D3 作全部 25 次交叉比较，公开运行的值有 {sum(v > u for u,v in product(d3a,d3b))} 次较高。"
          "比较复用同一批观测值，独立样本量没有增加。\n")
    print("## 解释边界\n")
    print("历史按结束时刻减耗时，公开运行按开始时刻加耗时估算区间。"
          f"各 153 对请求中，区间有正长度交集的分别为 {overlaps(a)} 对与 {overlaps(b)} 对。"
          "采集调度可能不同，无法据此确定服务端并发。\n")
    print("每批每道 D 题仅 5 次，两批采集时段不同，执行环境未作配对控制。D 题未设 seed、temperature 或 reasoning_effort。"
          "P1 的上限、任务和推理设置不同，应分开统计。无法据此推断总体分布发生变化、确认底层模型身份或判定平台履约情况。\n")
    print("公开归档未包含原始响应与原始请求编号，除 P1 候选正文对照外，无法从原文独立复算这些摘要和响应字段。"
          "这些核验只涉及记录内部一致性。")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    sources = read_sources(*map(Path, sys.argv[1:]))
    report(*sources, check_rows(*sources))
