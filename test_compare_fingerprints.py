"""离线覆盖对齐、缺失值、截断、错误分类及 CLI 的校验边界。"""
import io
import sys
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

from compare_fingerprints import main, render
from fingerprint_plan import plan_record


def fixtures():
    rows = []
    for r in plan_record()["requests"]:
        r.pop("body")
        r.update(status="ok", http_status=200, finish_reason="stop",
                 prompt_tokens=10, completion_tokens=17, reasoning_tokens=0,
                 reasoning_chars=None, total_tokens=27, content_chars=3)
        rows.append(r)
    return rows


def row(rows, case):
    return next(r for r in rows if r["case"] == case)


def cells(report, label):
    line = next(line for line in report.splitlines() if line.startswith("| " + label + " | "))
    return line.split(" | ")[1:-1] + [line.split(" | ")[-1].removesuffix(" |")]


class ComparisonTest(unittest.TestCase):
    def setUp(self):
        self.a = fixtures()
        self.b = fixtures()

    def test_match_by_case_and_endpoint(self):
        self.a.reverse()
        row(self.a, "B0-M4").update(prompt_tokens=20, finish_reason="length")
        row(self.a, "B1-M4").update(prompt_tokens=19, finish_reason="length")
        row(self.b, "B0-M3").update(prompt_tokens=0)
        row(self.b, "B1-M3").update(prompt_tokens=12)
        result = render(self.a, self.b, "live")
        self.assertEqual(cells(result, "B1 减 B0 的净增"),
                         ["-1", "+0", "异", "+0", "+12", "异", "异", "异"])
        self.assertIn("live · 真实请求", result)
        self.assertIn("| 1 | B0-M4 | 200 / ok / — | 200 / ok / — |", result)

    def test_missing_and_invalid_inputs(self):
        self.a.remove(row(self.a, "B0-M3"))
        row(self.a, "B1-M4")["prompt_tokens"] = None
        row(self.b, "B0-M4").update(status="http_error", http_status=400)
        result = render(self.a, self.b, "offline")
        self.assertIn("模拟数据", result)
        self.assertIn("**未完成**", result)
        self.assertIn("缺行", result)
        self.assertEqual(cells(result, "B1 减 B0 的净增"), ["—", "—", "—", "—", "+0", "—", "—", "—"])
        self.assertEqual(cells(result, "B2 减 B0 的净增"), ["+0", "—", "—", "—", "+0", "—", "—", "—"])

    def test_features_and_truncation(self):
        for r in self.a + self.b:
            r.update(logprobs_state="absent", probability_valid=False, flag_valid=True, tool_count=1,
                     tool_name_valid=True, tool_args_valid=True)
        row(self.a, "P2-M3").update(logprobs_state="present", probability_valid=True, top_logprobs_count=0)
        row(self.b, "J1-M3").update(finish_reason="length", flag_valid=False)
        row(self.b, "T1-M4").update(finish_reason="tool_calls", tool_args_valid=False)
        result = render(self.a, self.b, "offline")
        self.assertEqual(cells(result, "P2 有效概率"), ["否", "是", "异", "否", "否", "同", "同", "异"])
        self.assertEqual(cells(result, "P2 候选数"), ["—", "0", "—", "—", "—", "—", "—", "—"])
        self.assertEqual(cells(result, "J1 JSON 合规"), ["是", "是", "同", "是", "否†", "—", "同", "—"])
        self.assertEqual(cells(result, "T1 参数符合"), ["是", "是", "同", "否", "是", "异", "异", "同"])
        self.assertEqual(cells(result, "D1 推理字符"), ["—"] * 8)
        self.assertEqual(cells(result, "D2 推理 token"), ["0", "0", "同", "0", "0", "同", "同", "同"])

    def test_observed_errors_and_stop(self):
        row(self.a, "D3-M4").update(status="api_error", error_code="2013", finish_reason=None)
        row(self.a, "D3-M3").update(status="http_error", http_status=422, error_code="other", finish_reason=None)
        row(self.b, "D3-M3").update(status="http_error", http_status=400, error_code="other", finish_reason=None)
        result = render(self.a, self.b, "offline")
        self.assertIn("| MiniMax 官方 | 24 | 24 | 22 | 2 | 0 | 0 | 完整 |", result)
        self.assertEqual(cells(result, "D3 HTTP"), ["200", "422", "异", "200", "400", "异", "同", "异"])
        self.assertEqual(cells(result, "D3 错误码"), ["2013", "other", "—", "—", "other", "—", "—", "—"])
        row(self.a, "D3-M4").update(status="transport_error", error_code=None, http_status=None)
        self.assertIn("**未完成**", render(self.a, self.b, "offline"))

    def test_wrong_identity_or_duplicate(self):
        for field in ("seq", "case", "request_sha256", "model"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                render([{**self.a[0], field: "wrong"}], self.b, "live")
        with self.assertRaises(ValueError):
            render([self.a[0]] * 2, self.b, "live")

    def test_no_raw_payload(self):
        self.a[0].update(content="DO_NOT_EMIT", response_model="DO_NOT_EMIT",
                         content_sha256="DO_NOT_EMIT", total_tokens="DO_NOT_EMIT")
        self.assertNotIn("DO_NOT_EMIT", render(self.a, self.b, "live"))

    def test_cli(self):
        for expected, effects in (
            (0, [(self.a, {"complete": True}), (self.b, {"complete": True})]),
            (1, [(self.a, {"complete": True}), (self.b[:1], {"complete": False})]),
            (2, [(self.a, {"complete": True}), ValueError("DO_NOT_EMIT")]),
        ):
            verify = Mock(side_effect=effects)
            out, err = io.StringIO(), io.StringIO()
            module = SimpleNamespace(verify=verify)
            with self.subTest(expected=expected), patch.dict(sys.modules, verify_fingerprint=module):
                with redirect_stdout(out), redirect_stderr(err):
                    status = main(["--mode", "offline", "--minimax", "a.tar.gz", "--sophnet", "b.tar.gz"])
                self.assertEqual(status, expected)
                self.assertEqual(verify.call_args_list, [call(Path("a.tar.gz"), "offline", "minimax"),
                                                         call(Path("b.tar.gz"), "offline", "sophnet")])
                self.assertNotIn("DO_NOT_EMIT", out.getvalue() + err.getvalue())
                self.assertEqual(bool(out.getvalue()), expected != 2)
                self.assertEqual("**未完成**" in out.getvalue(), expected == 1)


if __name__ == "__main__":
    unittest.main()
