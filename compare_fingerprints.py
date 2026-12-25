"""校验两份指纹归档，输出按请求对齐的 Markdown 报告。"""
import argparse
import sys
from pathlib import Path

import probe
from fingerprint_plan import plan_record


PROVIDERS = ("MiniMax 官方", "SophNet")
LABELS = {
    "status": ("ok", "http_error", "api_error", "transport_error", "invalid_response", "too_large"),
    "response_model": ("MiniMax-M3", "MiniMax-M4", "minimax-m3", "minimax-m4", "other"),
    "finish_reason": (*probe.FINISH, "other"),
    "error_code": ("2013", "other"),
    "logprobs_state": ("absent", "null", "present", "unavailable"),
}
FLAGS = ("tool_name_valid", "tool_args_valid", "flag_valid", "probability_valid")
META = ("status", "http_status", "error_code", "finish_reason")


def _value(row, key):
    # 只输出固定枚举、布尔或计数。报告不插入响应、摘要、请求 ID 或归档路径。
    value = row.get(key)
    if key in LABELS:
        return value if type(value) is str and value in LABELS[key] else None
    if key in FLAGS:
        return value if type(value) is bool else None
    return value if type(value) is int and value >= 0 else None


def _show(value):
    if value is None:
        return "—"
    if type(value) is bool:
        return "是" if value else "否"
    return str(value)


def _index(rows, plan):
    index = {}
    for row in rows:
        case = row["case"]
        if case in index or case not in plan:
            raise ValueError("case")
        if any(row[key] != plan[case][key] for key in ("seq", "model", "request_sha256")):
            raise ValueError("request")
        index[case] = row
    return index


def _complete(rows, planned):
    def observed(row):
        return (row["status"] == "ok"
                or (row["status"] == "http_error" and row.get("http_status") in (400, 422))
                or (row["status"] == "api_error" and row.get("error_code") == "2013"))
    return len(rows) == planned and all(observed(row) for row in rows)


def _measure(index, group, suffix, field):
    row = index.get(group + suffix, {})
    if field == "delta":
        base = index.get("B0" + suffix, {})
        a, b = _value(row, "prompt_tokens"), _value(base, "prompt_tokens")
        if row.get("status") != "ok" or base.get("status") != "ok" or a is None or b is None:
            return "—", None
        return f"{a - b:+d}", a - b

    value = _value(row, field)
    label = _show(value)
    if value in (None, "other", "unavailable"):
        return label, None
    if field not in META:
        if row.get("status") != "ok":
            return label, None
        if field != "prompt_tokens" and row.get("finish_reason") not in ("stop", "tool_calls", "function_call"):
            return label + "†", None
    return label, value


def _compare(a, b):
    if a is None or b is None:
        return "—"
    return "同" if a == b else "异"


def _table(header, rows):
    def line(cells):
        return "| " + " | ".join(map(str, cells)) + " |"
    return "\n".join([line(header), line(["---"] * len(header)), *(line(row) for row in rows)])


def _matrix(indices, metrics):
    header = ("条件与指标", "官方 M4", "官方 M3", "官方两型号", "SophNet M4", "SophNet M3",
              "SophNet 两型号", "M4 跨端", "M3 跨端")
    rows = []
    for group, label, key in metrics:
        cells = [_measure(index, group, suffix, key) for index in indices for suffix in ("-M4", "-M3")]
        (a, b, c, d), (av, bv, cv, dv) = zip(*cells)
        rows.append((group + " " + label, a, b, _compare(av, bv), c, d, _compare(cv, dv),
                     _compare(av, cv), _compare(bv, dv)))
    return _table(header, rows)


def _details(indices, plan, columns):
    header = ["序号", "用例"]
    for label, _ in columns:
        header.extend(name + " " + label for name in PROVIDERS)
    rows = []
    for case, request in plan.items():
        cells = [request["seq"], case]
        for _, keys in columns:
            for index in indices:
                if case not in index:
                    cells.append("缺行")
                else:
                    cells.append(" / ".join(_show(_value(index[case], k)) for k in keys))
        rows.append(cells)
    return _table(header, rows)


def render(a, b, mode, *, summaries=None):
    """输入为两端已校验的观测行。按固定计划排列，允许缺行，不补造结果。"""
    if mode not in ("offline", "live"):
        raise ValueError("mode")
    plan = {r["case"]: r for r in plan_record()["requests"]}
    indices = [_index(rows, plan) for rows in (a, b)]
    counts = []
    for i, rows in enumerate((a, b)):
        ok = sum(r["status"] == "ok" for r in rows)
        length = sum(r.get("finish_reason") == "length" for r in rows)
        complete = _complete(rows, len(plan)) and (summaries is None or summaries[i]["complete"] is True)
        counts.append((PROVIDERS[i], len(plan), len(rows), ok, len(rows) - ok, len(plan) - len(rows),
                       length, "完整" if complete else "**未完成**"))
    lines = [
        "# MiniMax 官方与 SophNet 同协议指纹对照",
        "**live · 真实请求**" if mode == "live" else "**offline · 模拟数据，仅验证流程，不代表服务表现。**",
        _table(("端点", "计划", "已记录", "ok", "失败", "缺行", "length 截断", "执行情况"), counts),
        "完整要求 24 条均为 ok 或约定的错误观测。HTTP 400 / 422 及业务错误 2013 计入失败，允许继续。"
        "缺行表示没有记录，— 表示字段缺失或不可比。0 和否均为实际记录。",
        "每组每个型号在每端只请求一次。下表的同、异仅比较本次观测值。"
        "两型号列比较同一端的 M4 和 M3，跨端列比较同一型号。"
        "输出指标遇到截断、过滤或结束原因不明时保留原值并标 †，不参与同异判定。"
        "错误请求仅比较状态等元数据，other 和 unavailable 不判同异。",
        "## 输入计量",
        "B0 为共同前缀。B1 追加 16 个预组合 é，B2 追加 16 组 e 与 U+0301，B3 追加中英混合文本及空白。"
        "净增为同端同型号的输入 token 数减 B0。缺任一有效计数则留空。输出截断不影响输入比较。",
        _matrix(indices, [("B0", "输入", "prompt_tokens"),
                          *[(g, "减 B0 的净增", "delta") for g in ("B1", "B2", "B3")]]),
        "## 概率与结构化输出",
        "P1 请求 logprobs，P2 另请求 top_logprobs=5，均为 low。有效概率要求非空且每项 logprob 为非正有限数。"
        "候选数为各项 top_logprobs 列表长度之和，缺任一列表时无值。"
        "J1 指定 json_object。JSON 合规要求对象只有 flag 且值为数字 1。",
        _matrix(indices, [(g, label, key) for g in ("P1", "P2") for label, key in (
            ("概率字段", "logprobs_state"), ("有效概率", "probability_valid"), ("条目数", "logprobs_count"),
            ("候选数", "top_logprobs_count"), ("JSON 合规", "flag_valid"))]
            + [("J1", "JSON 合规", "flag_valid")]),
        "## 强制工具调用",
        'T1 要求恰好一次 record_reading，参数为 {"station":"A7","value":17}。仅核对返回的调用记录。',
        _matrix(indices, [("T1", "调用次数", "tool_count"), ("T1", "名称符合", "tool_name_valid"),
                          ("T1", "参数符合", "tool_args_valid")]),
        "## 思考控制",
        "D0 省略 reasoning_effort，D1 为 low，D2 为 max，三组上限均为 2048。"
        "D3 指定 thinking.type=disabled，上限 512。未返回推理字段不能证明没有内部推理。",
        _matrix(indices, [("D3", "HTTP", "http_status"), ("D3", "状态", "status"), ("D3", "错误码", "error_code")]
            + [(g, label, key) for g in ("D0", "D1", "D2", "D3") for label, key in (
                ("结束原因", "finish_reason"), ("推理 token", "reasoning_tokens"),
                ("推理字符", "reasoning_chars"), ("输出 token", "completion_tokens"))]),
        "## 逐条状态",
        _details(indices, plan, [("HTTP / 状态 / 错误码", ("http_status", "status", "error_code")),
                                 ("模型回显 / 结束原因", ("response_model", "finish_reason"))]),
        "## 逐条计量",
        "输入、输出、总计和推理 token 均采用服务返回值，不对缺项求和或反推。字符数与 token 数分列。",
        _details(indices, plan, [("输入 / 输出 / 总计", ("prompt_tokens", "completion_tokens", "total_tokens")),
                                 ("推理 token / 推理字符 / 正文字符",
                                  ("reasoning_tokens", "reasoning_chars", "content_chars"))]),
        "## 证据边界",
        "两端按同一计划核对请求体摘要。服务模板、参数支持、协议转换、计量口径与采样波动均可影响结果。"
        "模型回显是响应字段。单次差异不足以认定换模，相同观测也不能证明底层权重一致。",
    ]
    return "\n\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--mode", choices=("offline", "live"), required=True)
    parser.add_argument("--minimax", type=Path, required=True)
    parser.add_argument("--sophnet", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        from verify_fingerprint import verify

        a, sa = verify(args.minimax, args.mode, "minimax")
        b, sb = verify(args.sophnet, args.mode, "sophnet")
        report = render(a, b, args.mode, summaries=(sa, sb))
        complete = all(s["complete"] is True and _complete(rows, 24) for rows, s in ((a, sa), (b, sb)))
    except Exception:
        print("归档校验或比对失败，未生成报告。", file=sys.stderr)
        return 2
    print(report, end="")
    return 0 if complete else 1


if __name__ == "__main__":
    sys.exit(main())
