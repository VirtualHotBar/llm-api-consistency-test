"""离线验证计划顺序、预算、请求摘要及输入完整性。"""

import hashlib
import json
import unittest
from pathlib import Path
from unittest.mock import patch

import probe
from fingerprint_plan import plan_record


def digest(obj):
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class FingerprintPlanTest(unittest.TestCase):
    def setUp(self):
        self.plan = plan_record()
        self.rows = self.plan["requests"]
        self.m4 = {r["case"][:2]: r["body"] for r in self.rows if r["case"].endswith("-M4")}

    def test_frozen_plan(self):
        self.assertEqual(self.plan, plan_record())
        self.assertEqual(self.plan["schema"], 3)
        self.assertEqual(digest(self.plan),
                         "c8b06f6e6deab1b4c2619a003c01a00b429598084436852c3349c576a0ebd24a")
        self.assertEqual(len(self.rows), 24)
        self.assertEqual(sum(r["body"]["max_tokens"] for r in self.rows), 17152)
        self.assertEqual(len({r["request_sha256"] for r in self.rows}), 24)

    def test_only_model_differs(self):
        groups = "B0 P1 D0 B1 P2 D1 B2 T1 D2 B3 J1 D3".split()
        for i, group in enumerate(groups):
            pair = self.rows[2*i:2*i+2]
            suffixes = ("M4", "M3") if i % 2 == 0 else ("M3", "M4")
            for j, (row, suffix) in enumerate(zip(pair, suffixes, strict=True)):
                self.assertEqual(row["seq"], 2*i+j+1)
                self.assertEqual(row["case"], f"{group}-{suffix}")
                self.assertEqual(row["model"], "MiniMax-" + suffix)
                self.assertEqual(row["body"], {**self.m4[group], "model": row["model"]})
                self.assertIs(row["body"]["stream"], False)
                self.assertEqual(row["request_sha256"], digest(row["body"]))

    def test_tokenization_inputs(self):
        prompts = [self.m4[f"B{i}"]["messages"][0]["content"] for i in range(4)]
        self.assertEqual(prompts[1], prompts[0] + "\u00e9" * 16)
        self.assertEqual(prompts[2], prompts[0] + "e\u0301" * 16)
        self.assertEqual(prompts[3], prompts[0] + "蓝天  blue\t天空  sky 42")

    def test_options(self):
        m = self.m4
        self.assertIs(m["P1"]["logprobs"], True)
        self.assertEqual(m["P1"]["reasoning_effort"], "low")
        self.assertNotIn("top_logprobs", m["P1"])
        self.assertEqual(m["P2"], {**m["P1"], "top_logprobs": 5})
        self.assertEqual(m["J1"]["messages"], m["P1"]["messages"])
        self.assertEqual(m["J1"]["response_format"], {"type": "json_object"})
        self.assertNotIn("reasoning_effort", m["D0"])
        self.assertEqual(m["D1"], {**m["D0"], "reasoning_effort": "low"})
        self.assertEqual(m["D2"], {**m["D0"], "reasoning_effort": "max"})
        self.assertEqual(m["D3"], {**m["D0"], "max_tokens": 512, "thinking": {"type": "disabled"}})

    def test_tool(self):
        body = self.m4["T1"]
        tool, = body["tools"]
        self.assertEqual(tool["function"]["name"], "record_reading")
        self.assertEqual(body["tool_choice"], {"type": "function", "function": {"name": "record_reading"}})
        params = tool["function"]["parameters"]
        self.assertEqual(params["required"], ["station", "value"])
        self.assertIs(params["additionalProperties"], False)
        # 模拟调用方修改一个嵌套对象，另一模型和下一次计划都应不受影响。
        params["required"].clear()
        other = next(r["body"] for r in self.rows if r["case"] == "T1-M3")
        self.assertEqual(other["tools"][0]["function"]["parameters"]["required"], ["station", "value"])
        self.assertNotEqual(self.plan, plan_record())

    def test_modified_prompt_rejected(self):
        read = Path.read_bytes
        for case in ("P1", "D1"):
            name, _ = probe.CASES[case]
            def modified(path):
                raw = read(path)
                return raw + b" " if path.name == Path(name).name else raw

            with self.subTest(case=case), patch.object(Path, "read_bytes", modified):
                with self.assertRaisesRegex(ValueError, "case digest"):
                    plan_record()


if __name__ == "__main__":
    unittest.main()
