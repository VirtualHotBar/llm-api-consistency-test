"""生成两端共用的 24 条 Chat Completions 请求计划。仅离线构造。"""

import json
from copy import deepcopy
from pathlib import Path

import probe


def _prompt(case):
    name, expected = probe.CASES[case]
    raw = (Path(probe.__file__).resolve().parent / name).read_bytes()
    if probe.sha(raw) != expected:
        raise ValueError("case digest")
    return json.loads(raw)["messages"][0]["content"]


def _groups():
    # B1、B2 只改变 Unicode 表示，保留码位和空白。B0 给出相同前缀的基线。
    prefix = "Reply only OK. Sample:\n"
    flag = _prompt("P1")
    question = _prompt("D1")
    probs = {"reasoning_effort": "low", "logprobs": True}
    function = {
        "name": "record_reading",
        "description": "Record a station reading.",
        "parameters": {
            "type": "object",
            "properties": {"station": {"type": "string"}, "value": {"type": "integer"}},
            "required": ["station", "value"],
            "additionalProperties": False,
        },
    }
    forced = {
        "tools": [{"type": "function", "function": function}],
        "tool_choice": {"type": "function", "function": {"name": function["name"]}},
    }
    return (
        ("B0", prefix, 96, {}),
        ("P1", flag, 256, probs),
        ("D0", question, 2048, {}),
        ("B1", prefix + "\u00e9" * 16, 96, {}),
        ("P2", flag, 256, {**probs, "top_logprobs": 5}),
        ("D1", question, 2048, {"reasoning_effort": "low"}),
        ("B2", prefix + "e\u0301" * 16, 96, {}),
        ("T1", 'Call record_reading once with station "A7" and integer value 17.', 512, forced),
        ("D2", question, 2048, {"reasoning_effort": "max"}),
        ("B3", prefix + "蓝天  blue\t天空  sky 42", 96, {}),
        ("J1", flag, 512, {"response_format": {"type": "json_object"}}),
        ("D3", question, 512, {"thinking": {"type": "disabled"}}),
    )


def plan_record():
    requests = []
    for i, (group, prompt, limit, options) in enumerate(_groups()):
        models = ("M4", "M3") if i % 2 == 0 else ("M3", "M4")
        for suffix in models:
            model = "MiniMax-" + suffix
            body = dict(model=model, stream=False, max_tokens=limit,
                        messages=[{"role": "user", "content": prompt}], **deepcopy(options))
            requests.append(dict(seq=len(requests) + 1, case=group + "-" + suffix,
                                 model=model, body=body, request_sha256=probe.sha(probe.encode(body))))
    return {"schema": 3, "requests": requests}
