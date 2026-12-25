"""Offline regression tests for matched differences, exclusions and missing data."""
import io
import json
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import analyze_paired as analysis
import paired
from verify_paired import verify


class AnalysisTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.conn = self.enterContext(patch.object(paired.http.client, "HTTPSConnection",
                                                   side_effect=AssertionError("network")))

    def tearDown(self):
        self.conn.assert_not_called()

    def dataset(self, size=48, errors=None):
        out = self.root / "paired-evidence"
        normal = paired.simulate

        def simulate(req):
            code = (errors or {}).get(req["seq"])
            return (code, b"synthetic-marker", None) if code else normal(req)

        with patch.object(paired, "simulate", side_effect=simulate), redirect_stdout(io.StringIO()):
            paired.run("offline", size, out)
        return verify(out, "offline", size, seal=True)

    def invoke(self, size=48, mode="offline"):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = analysis.main([str(self.root / "paired-evidence"),
                                  "--mode", mode, "--size", str(size)])
        self.assertNotIn("synthetic-marker", out.getvalue() + err.getvalue())
        return code, out.getvalue(), err.getvalue()

    def test_offline_cli_and_integrity(self):
        rows, summary = self.dataset()
        code, md, err = self.invoke()
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(md, analysis.render(rows, summary))
        self.assertEqual(md.count("| 6/6 | 0/6/0 | 0 |"), 4)
        self.assertIn("离线模拟", md)
        self.assertIn("签名需另验", md)
        self.assertNotIn(str(self.root), md)
        self.assertNotIn(rows[0]["request_id_sha256"], md)
        self.assertEqual(self.invoke(mode="live")[0], 2)
        p = self.root / "paired-evidence" / "summary.json"
        p.write_bytes(b"{}")
        self.assertEqual(self.invoke()[:2], (2, ""))

    def test_case_round_matching_direction_and_median(self):
        rows, summary = self.dataset()
        delta = {("D1", 1): 5, ("D1", 2): -1, ("D2", 1): 2, ("D2", 2): 0,
                 ("D3", 1): 4, ("D3", 2): -3}
        for r in rows:
            if r["arm"] in ("m4_default", "m4_max"):
                r.update(completion_tokens=22, total_tokens=32, reasoning_tokens=10)
                if r["arm"] == "m4_max":
                    r["reasoning_tokens"] += delta[r["case"], r["round"]]
        snapshot = json.dumps(rows)
        md = analysis.render(rows, summary)
        self.assertEqual(json.dumps(rows), snapshot)
        self.assertIn("| M4 默认 → M4 max | 6/6 | 3/1/2 | 1 | 10→15（+5） / 10→9（-1） | "
                      "10→12（+2） / 10→10（+0） | 10→14（+4） / 10→7（-3） |", md)
        self.assertIn("| M4 默认 → M3 默认 | 6/6 | 0/0/6 | -8 |", md)
        self.assertIn("11（7–15）", md)

    def test_exclude_only_the_affected_pairs_and_keep_raw_observations(self):
        rows, summary = self.dataset()
        records = [r for r in rows if r["arm"] == "m4_high"]
        for r, change in zip(records, [{"finish_reason": "length"}, {"reasoning_tokens": None},
                                       {"content_chars": 0}, {"response_model": "MiniMax-M3"},
                                       {"response_model": "minimax-m4"}, {"total_tokens": 11}]):
            r.update(change)
        md = analysis.render(rows, summary)
        self.assertIn("| M4 low → M4 high | 0/6 | 0/0/0 | — |", md)
        self.assertIn("| M4 high | 0/6/6 | 200×6 | 1 |", md)
        self.assertIn("| 2, —, 2, 2, 2, 2 | — | — | — |", md)
        self.assertEqual(md.count("| 6/6 | 0/6/0 | 0 |"), 3)
        for reason in ("截断", "正文空", "模型名大小写不同", "模型名不符或缺失", "总量不符", "计量缺项"):
            self.assertIn(reason, md)
        self.assertIn("10/6/16/—", md)

    def test_zero_is_not_missing(self):
        rows, summary = self.dataset()
        low = [r for r in rows if r["arm"] == "m3_low"]
        low[0].update(reasoning_tokens=0, reasoning_chars=None, reasoning_sha256=None)
        low[1].update(reasoning_tokens=0)
        low[2].update(reasoning_chars=None, reasoning_sha256=None)
        low[3].update(reasoning_tokens=7)
        low[4].update(prompt_tokens=None)
        low[5].update(completion_tokens=2100, total_tokens=2110)
        md = analysis.render(rows, summary)
        self.assertIn("| M3 默认 → M3 low | 1/6 | 0/0/1 | -2 |", md)
        self.assertIn("| 0（0–0） | 10（10–10） | — |", md)
        for msg in ("有独立文本但思考计量为零", "有思考计量但无独立文本", "思考计量超过生成量",
                    "超生成上限", "计量缺项", "可能是接口未展示"):
            self.assertIn(msg, md)

    def test_p1_request_variants_and_observed_states(self):
        rows, summary = self.dataset(errors={1: 400, 13: 422})
        p = [r for r in rows if r["arm"] == "m4_probs"]
        for r, state in zip(p, ["absent", "null"]):
            r.update(logprobs_state=state, logprobs_count=None, top_logprobs_count=None,
                     logprobs_sha256=None)
        p[1]["flag_valid"] = False
        md = analysis.render(rows, summary)
        self.assertIn("通过 / 未通过 / 通过 | 缺失 / null / 有值 | — / — / 1 | — / — / 0 |", md)
        self.assertIn("| M4 不传 | 3/3 | 1 / 24 / 48 | 400 / 200 / 200 |", md)
        self.assertIn("| M3 true + 5 | 3/3 | 13 / 28 / 36 | 422 / 200 / 200 |", md)
        self.assertIn("不可用 / 有值 / 有值", md)
        self.assertEqual(md.count("| 6/6 | 0/6/0 | 0 |"), 4)

    def test_partial_archive_exit_code_and_denominators(self):
        self.dataset(errors={2: 400, 4: 500})
        code, md, _ = self.invoke()
        self.assertEqual(code, 1)
        self.assertIn("已尝试 4 条，成功解析 2 条，失败 2 条，中途停止", md)
        self.assertIn("| M4 默认 | 0/1/6 | 400×1 |", md)
        self.assertIn("| M3 默认 | 0/1/6 | 500×1 |", md)
        self.assertIn("| M4 max | 0/0/6 |", md)
        self.assertEqual(md.count("| 0/6 | 0/0/0 | — |"), 4)

    def test_small_plan_does_not_invent_missing_conditions(self):
        self.dataset(size=18)
        code, md, _ = self.invoke(size=18)
        self.assertEqual(code, 0)
        self.assertEqual(md.count("| 3/3 | 0/3/0 | 0 |"), 2)
        for condition in ("M3 true + 5", "M3 low", "M4 max"):
            self.assertNotIn(condition, md)


if __name__ == "__main__":
    unittest.main()
