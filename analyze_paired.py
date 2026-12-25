"""按公开配对计划输出 Markdown。仅核对归档一致性，不验证签名。"""
import argparse
from collections import Counter
from pathlib import Path
from statistics import median
import sys
import tarfile
import zlib

from paired import D_ARMS, OPEN, P_ARMS, plan_record
from verify_paired import verify


COMPARISONS = (("m4_default", "m4_max"), ("m4_low", "m4_high"),
               ("m3_default", "m3_low"), ("m4_default", "m3_default"))
LABELS = {
    "m4_default": "M4 默认", "m4_low": "M4 low", "m4_high": "M4 high", "m4_max": "M4 max",
    "m3_default": "M3 默认", "m3_low": "M3 low", "m4_plain": "M4 不传",
    "m4_probs": "M4 仅 true", "m4_top5": "M4 true + 5", "m3_top5": "M3 true + 5",
}
USAGE = ("prompt_tokens", "completion_tokens", "total_tokens", "reasoning_tokens")
PROBS = {"absent": "缺失", "null": "null", "present": "有值", "unavailable": "不可用"}


def text(value):
    return "—" if value is None else str(value)


def span(group, field):
    values = [r[field] for r in group if r[field] is not None]
    if not values:
        return "—"
    suffix = f" n={len(values)}" if len(values) != len(group) else ""
    return f"{median(values):.12g}（{min(values)}–{max(values)}）{suffix}"


def counts(group, field):
    counter = Counter(text(r[field]) for r in group)
    return "、".join(f"{s}×{n}" for s, n in sorted(counter.items())) or "—"


def issues(row, body):
    if row["status"] != "ok":
        return [row["status"]]
    errors = []
    if row["finish_reason"] != "stop":
        errors.append("截断" if row["finish_reason"] == "length" else "未正常结束")
    if row["response_model"] != body["model"]:
        if (row["response_model"] or "").lower() == body["model"].lower():
            errors.append("模型名大小写不同")
        else:
            errors.append("模型名不符或缺失")
    if not row["content_chars"]:
        errors.append("正文空")
    if row["case"] == "P1" and not row["flag_valid"]:
        errors.append("flag 未通过")
    p, c, t, r = (row[k] for k in USAGE)
    if None in (p, c, t, r):
        errors.append("计量缺项")
    if None not in (p, c, t) and p + c != t:
        errors.append("总量不符")
    if p == 0 or c == 0:
        errors.append("输入或生成计数为零")
    if c is not None and c > body["max_tokens"]:
        errors.append("超生成上限")
    if None not in (r, c) and r > c:
        errors.append("思考计量超过生成量")
    if r is not None and bool(r) != bool(row["reasoning_chars"]):
        errors.append("有思考计量但无独立文本" if r else "有独立文本但思考计量为零")
    return errors


def compare(index, rounds, left, right):
    """Only matched case and round pairs. Positive differences mean right > left."""
    deltas, detail = [], []
    for case in OPEN:
        cells = []
        for rnd in rounds:
            a, b = (index.get((case, rnd, arm)) for arm in (left, right))
            if a is None or b is None:
                cells.append("—")
                continue
            delta = b - a
            deltas.append(delta)
            cells.append(f"{a}→{b}（{delta:+d}）")
        detail.append(" / ".join(cells))
    return deltas, detail


def render(rows, summary):
    size = summary["planned"]
    plan = plan_record(size)["requests"]
    arms = Counter(q["arm"] for q in plan)
    rounds = range(1, 3 if size == 48 else 2)
    flags = {r["seq"]: issues(r, plan[r["seq"]-1]["body"]) for r in rows}
    index = {(r["case"], r["round"], r["arm"]): r["reasoning_tokens"] for r in rows
             if r["case"] in OPEN and not flags[r["seq"]]}
    source = "离线模拟" if summary["mode"] == "offline" else "实测记录"
    state = "执行完毕" if summary["complete"] else "中途停止"
    lines = [f"# MiniMax 配对结果（{source}）", "",
             f"计划 {size} 条，已尝试 {len(rows)} 条，成功解析 {summary['succeeded']} 条，"
             f"失败 {summary['failed']} 条，{state}。归档内容已核对，签名需另验。", ""]
    if summary["mode"] == "offline":
        lines.extend(["本表为合成数据，仅演示统计流程。", ""])

    def table(*names):
        add(*names)
        add(*(["---"] * len(names)))

    def add(*cells):
        lines.append("| " + " | ".join(map(text, cells)) + " |")

    lines.extend(["## 开放题配对", "",
                  "按同题同轮比较 reasoning_tokens。箭头从前项指向后项，括号为后项减前项。"
                  "每题按轮次排列，斜线分隔。— 表示缺失、不适用或无法配对。", ""])
    table("条件", "完整/计划", "增/平/降", "差值中位数", *OPEN)
    for a, b in COMPARISONS:
        if not arms[a] or not arms[b]:
            continue
        delta, detail = compare(index, rounds, a, b)
        signs = "/".join(map(str, (sum(d > 0 for d in delta), delta.count(0), sum(d < 0 for d in delta))))
        add(f"{LABELS[a]} → {LABELS[b]}", f"{len(delta)}/{arms[a]}", signs,
            f"{median(delta):g}" if delta else None, *detail)
    lines.extend(["", "## 开放题各条件", "",
                  "有效记录须 HTTP 200、解析成功、以 stop 结束、回显模型名逐字一致、正文非空、"
                  "计量完整且通过下列检查。所有观测按采样顺序列出，序号对应 samples.jsonl 行号。"
                  "最后三列仅统计有效记录，格式为中位数（最小–最大）。字符数缺失时只统计已报告值，缺失不补零。", ""])
    table("条件", "有效/尝试/计划", "HTTP", "length", "模型回显", "全部序号", "全部思考 token",
          "思考 token", "正文字符数", "思考字段字符数")
    for arm in D_ARMS:
        if not arms[arm]:
            continue
        group = [r for r in rows if r["arm"] == arm]
        ok = [r for r in group if not flags[r["seq"]]]
        add(LABELS[arm], f"{len(ok)}/{len(group)}/{arms[arm]}", counts(group, "http_status"),
            sum(r["finish_reason"] == "length" for r in group), counts(group, "response_model"),
            ", ".join(str(r["seq"]) for r in group) or "—",
            ", ".join(text(r["reasoning_tokens"]) for r in group) or "—",
            span(ok, "reasoning_tokens"), span(ok, "content_chars"), span(ok, "reasoning_chars"))

    lines.extend(["", "## P1 固定答案", "",
                  "全部使用 low，每列按轮次排列。true 表示 logprobs=true，+ 5 另传 top_logprobs=5。"
                  "不传组仅作对照。flag 表示采集器对单键 JSON 及数字 1 的检查。"
                  "概率有值仅指字段存在且非 null，候选数为各条目 top_logprobs 数量之和。", ""])
    table("条件", "尝试/计划", "序号", "HTTP", "结束", "模型回显", "flag", "概率", "条目数", "候选数")
    for arm in P_ARMS:
        if not arms[arm]:
            continue
        group = [r for r in rows if r["arm"] == arm]

        def series(field, mapping=None):
            values = [r[field] for r in group]
            return " / ".join(text(mapping[v] if mapping else v) for v in values) or "—"

        add(LABELS[arm], f"{len(group)}/{arms[arm]}", series("seq"), series("http_status"),
            series("finish_reason"), series("response_model"),
            series("flag_valid", {True: "通过", False: "未通过", None: None}),
            series("logprobs_state", PROBS), series("logprobs_count"), series("top_logprobs_count"))

    flagged = [r for r in rows if flags[r["seq"]]]
    lines.extend(["", f"## 异常与排除记录（{len(flagged)} 条）", "",
                  "核对输入与生成之和、输入和生成非零、生成不超上限、思考不超生成及独立思考字段有无。"
                  "有思考计量却缺少独立文本，可能是接口未展示。字符数和 token 数没有固定换算关系。"
                  "异常记录保留原计量，开放题配对排除这些记录。", ""])
    if flagged:
        table("序号", "题/轮", "条件", "HTTP", "结束", "模型回显", "输入/生成/总/思考 token", "正文/思考字符", "备注")
        for r in flagged:
            add(r["seq"], f"{r['case']}/{r['round']}", LABELS[r["arm"]], r["http_status"],
                r["finish_reason"], r["response_model"], "/".join(text(r[k]) for k in USAGE),
                f"{text(r['content_chars'])}/{text(r['reasoning_chars'])}", "、".join(flags[r["seq"]]))
        lines.append("")
    lines.append("仅描述本批观测。样本量有限，无法由此确认底层模型身份或判断服务承诺是否兑现。")
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--mode", choices=("live", "offline"), required=True)
    parser.add_argument("--size", choices=(18, 48), type=int, required=True)
    args = parser.parse_args(argv)
    try:
        rows, summary = verify(args.archive, args.mode, args.size)
        print(render(rows, summary), end="")
    except (ValueError, TypeError, KeyError, OSError, tarfile.TarError, zlib.error,
            EOFError, RecursionError):
        print("归档核对失败。", file=sys.stderr)
        return 2
    return 0 if summary["complete"] else 1


if __name__ == "__main__":
    sys.exit(main())
