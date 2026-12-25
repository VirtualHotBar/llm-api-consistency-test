"""只运行 offline 计划。传输层测试使用内存假连接，不访问网络或凭据。"""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from itertools import product
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

import paired
import probe

PRIVATE = "synthetic-private-marker"
PINS = {18: "b871cea4b233a5bbce4ee96d7e5abfa2cb149987c4e1b6de941484f811952e5b",
        48: "155871ab94aa2c2c29f93862d89efd586fbcb8bf02dadd5e0efca963d53bec93"}


class PairedTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.https = self.enterContext(patch.object(paired.http.client, "HTTPSConnection",
                                                    side_effect=AssertionError("network")))
        self.key = Mock()
        self.enterContext(patch.object(paired, "os", Mock(environ=self.key, fsync=paired.os.fsync)))
        self.key.get.side_effect = AssertionError("credential")
        self.stdout = io.StringIO()
        self.enterContext(redirect_stdout(self.stdout))
        self.enterContext(redirect_stderr(self.stdout))

    def run_plan(self, name, size=18, code=0):
        out = self.root / name
        args = ["--mode", "offline", "--size", str(size), "--out", str(out)]
        self.assertEqual(paired.main(args), code)
        self.https.assert_not_called()
        self.key.get.assert_not_called()
        self.assertNotIn(PRIVATE, self.stdout.getvalue())
        files = {p.name: p.read_bytes() for p in out.iterdir()}
        self.assertEqual(set(files), {"plan.json", "samples.jsonl", "summary.json"})
        for data in files.values():
            self.assertNotIn(PRIVATE.encode(), data)
        self.assertEqual(probe.sha(files["plan.json"]), PINS[size])
        plan = json.loads(files["plan.json"])
        rows = [json.loads(line) for line in files["samples.jsonl"].splitlines()]
        self.assertEqual(files["samples.jsonl"], b"".join(probe.encode(r) + b"\n" for r in rows))
        allowed = set(probe.sample("offline", 1, "P1", 1, b"{}", None)) | {
            "round", "arm", "x_request_id_sha256"}
        for row, req in zip(rows, plan["requests"]):
            self.assertEqual(set(row), allowed)
            self.assertEqual((row["schema"], row["mode"], row["request_file"], row["repeat"]),
                             (2, "offline", "plan.json", req["round"]))
            for field in ("case", "seq", "round", "arm", "request_sha256"):
                self.assertEqual(row[field], req[field])
            self.assertEqual(row["request_sha256"], probe.sha(probe.encode(req["body"])))
        ok = sum(r["status"] == "ok" for r in rows)
        summary = dict(schema=2, mode="offline", planned=size, attempted=len(rows), succeeded=ok,
                       failed=len(rows)-ok, complete=(code == 0))
        self.assertEqual(files["summary.json"], probe.encode(summary) + b"\n")
        return rows

    def test_frozen_design_and_body_whitelist(self):
        for size in (18, 48):
            d = ["m4_default", "m4_low", "m4_high", "m3_default"]
            p = ["m4_plain", "m4_probs", "m4_top5"]
            if size == 48:
                d += ["m4_max", "m3_low"]
                p += ["m3_top5"]
            expected = list(product(["D1", "D2", "D3"], d, range(1, 3 if size == 48 else 2)))
            expected += list(product(["P1"], p, range(1, 4 if size == 48 else 3)))
            plan = paired.plan(size)
            self.assertEqual(len(plan), size)
            self.assertCountEqual([entry[:3] for entry in plan], expected)
            self.assertTrue(all(a[3] != b[3] for a, b in zip(plan, plan[1:])))
            if size == 48:
                opened = [(c, a) for c, a, _, _ in plan if c != "P1"]
                self.assertEqual(opened[:18], opened[18:][::-1])
            for case, arm, _, data in plan:
                path = Path(probe.__file__).resolve().parent / probe.CASES[case][0]
                prompt = json.loads(path.read_bytes())["messages"]
                model, variant = arm.split("_")
                body = dict(model="MiniMax-M3" if model == "m3" else "MiniMax-M4",
                            stream=False, max_tokens=256 if case == "P1" else 2048,
                            messages=prompt)
                if case == "P1":
                    body["reasoning_effort"] = "low"
                    if arm != "m4_plain":
                        body["logprobs"] = True
                    if arm.endswith("top5"):
                        body["top_logprobs"] = 5
                elif variant != "default":
                    body["reasoning_effort"] = variant
                self.assertEqual(probe.encode(body), data)

    def test_complete_offline(self):
        for size in (18, 48):
            rows = self.run_plan(str(size), size)
            self.assertEqual(len(rows), size)
            for row in rows:
                self.assertEqual(row["status"], "ok")
                self.assertEqual(row["response_model"], "MiniMax-" + row["arm"][:2].upper())
                self.assertEqual(row["total_tokens"], row["prompt_tokens"] + row["completion_tokens"])
                self.assertIsNone(row["x_request_id_sha256"])
                if row["case"] == "P1":
                    self.assertIs(row["flag_valid"], True)
                    self.assertEqual(row["logprobs_state"],
                                     "absent" if row["arm"] == "m4_plain" else "present")
            self.assertEqual(paired.main(["--mode", "offline", "--size", str(size),
                                          "--out", str(self.root / str(size))]), 2)

    def test_invalid_plan(self):
        for size in (0, 19, 49, 18.0, True):
            with self.assertRaises(ValueError):
                paired.plan(size)
        with patch.object(Path, "read_bytes", return_value=b"{}"):
            self.assertEqual(paired.main(["--mode", "offline", "--size", "18",
                                          "--out", str(self.root / "bad")]), 2)
        self.assertFalse((self.root / "bad").exists())
        for args in ([], ["--mode", "official"], ["--mode", "offline", "--size", "20"],
                     ["--mode", "offline", "--size", "18", "--url", "invalid"]):
            with self.assertRaises(SystemExit):
                paired.main(args + ["--out", str(self.root / "bad")])
        self.https.assert_not_called()

    def test_validation_errors_continue_even_on_last_row(self):
        normal = paired.simulate
        codes = {1: 400, 4: 422, 18: 400}

        def fake(req):
            if req["seq"] in codes:
                return codes[req["seq"]], PRIVATE.encode(), None
            return normal(req)

        with patch.object(paired, "simulate", side_effect=fake) as call:
            rows = self.run_plan("observed")
        self.assertEqual(len(rows), call.call_count)
        self.assertEqual(len(rows), 18)
        for seq, code in codes.items():
            r = rows[seq - 1]
            self.assertEqual((r["status"], r["http_status"]), ("http_error", code))
            self.assertEqual(r["response_sha256"], probe.sha(PRIVATE.encode()))
            self.assertIsNone(r["content_sha256"])
        self.assertIn("HTTP 400 × 2", self.stdout.getvalue())
        self.assertIn("HTTP 422 × 1", self.stdout.getvalue())

    def test_stop_no_retry(self):
        errors = [(code, PRIVATE.encode(), "http_error")
                  for code in (301, 307, 401, 402, 403, 404, 429, 500, 503)]
        errors.extend([(200, data, "invalid_response") for data in (
            b"{}", b"bad", b'{"choices":[]}', b'{"choices":[{"message":{"content":5}}]}')])
        errors.append((422, b"x" * (probe.MAX_BYTES + 1), "too_large"))
        for i, (code, data, status) in enumerate(errors):
            with self.subTest(i=i), patch.object(paired, "simulate",
                                                return_value=(code, data, None)) as call:
                rows = self.run_plan(f"halt-{i}", code=1)
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0]["status"], status)
                call.assert_called_once()
        ok = paired.simulate(paired.plan_record(18)["requests"][0])
        with patch.object(paired, "simulate", side_effect=[ok] * 17 + [TimeoutError(PRIVATE)]):
            rows = self.run_plan("last-failed", code=1)
        self.assertEqual(len(rows), 18)
        self.assertEqual(rows[-1]["status"], "transport_error")
        self.assertIsNone(rows[-1]["response_sha256"])

    def test_redaction_and_response_models(self):
        header = probe.sha((PRIVATE + "-header").encode())
        msg = {"content": PRIVATE, "reasoning_content": PRIVATE}
        probs = {"content": [{"token": PRIVATE, "top_logprobs": [{"token": PRIVATE}]}]}
        choice = {"message": msg, "finish_reason": PRIVATE, "logprobs": probs}
        models = ["MiniMax-M3", "minimax-m3", "MiniMax-M4", "minimax-m4", PRIVATE, None]
        data = [probe.encode({"id": PRIVATE, "model": model, "choices": [choice],
                              "usage": {"prompt_tokens": PRIVATE, "completion_tokens": True}})
                for model in models]
        with patch.object(paired, "simulate", side_effect=[(200, b, header) for b in data] * 3):
            rows = self.run_plan("redacted")
        self.assertEqual([r["response_model"] for r in rows[:6]], models[:4] + ["other", None])
        for r in rows:
            self.assertEqual(r["x_request_id_sha256"], header)
            self.assertEqual(r["request_id_sha256"], probe.sha(PRIVATE.encode()))
            self.assertEqual(r["finish_reason"], "other")
            self.assertIsNone(r["prompt_tokens"])
            self.assertIsNone(r["completion_tokens"])

    def test_transport_in_memory(self):
        self.https.side_effect = None
        conn = self.https.return_value
        fake = MagicMock(status=422, length=0)
        fake.__enter__.return_value = fake
        fake.read.return_value = b"{}"
        fake.getheader.return_value = PRIVATE
        conn.getresponse.return_value = fake
        self.assertEqual(paired.post(b"{}", PRIVATE), (422, b"{}", probe.sha(PRIVATE.encode())))
        self.https.assert_called_once_with("www.sophnet.com", 443, timeout=120)
        self.assertEqual(conn.request.call_args.args, ("POST", "/api/open-apis/v1/chat/completions", b"{}"))
        conn.request.assert_called_once()
        fake.getheader.assert_called_once_with("x-request-id")
        fake.read.assert_called_once_with(probe.MAX_BYTES + 1)
        conn.close.assert_called_once()
        fake.length = 5
        with self.assertRaises(paired.http.client.IncompleteRead):
            paired.post(b"{}", PRIVATE)
        self.assertEqual(conn.close.call_count, 2)


if __name__ == "__main__":
    unittest.main()
