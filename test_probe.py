"""全程离线。真实模式的测试也只使用内存里的假连接。"""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

import probe


MARKER = "mock-private-value"


class ProbeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.out = Path(temp.name) / "evidence"
        self.stdout = io.StringIO()
        self.stderr = io.StringIO()
        self.env = {"SOPHNET_API_KEY": MARKER}
        self.enterContext(patch.object(probe.os, "environ", self.env))
        self.https = self.enterContext(patch.object(probe.http.client, "HTTPSConnection"))
        self.connection = self.https.return_value

    def execute(self, mode="live"):
        with redirect_stdout(self.stdout), redirect_stderr(self.stderr):
            return probe.run(mode, self.out)

    def read(self):
        rows = [json.loads(line) for line in (self.out / "samples.jsonl").read_bytes().splitlines()]
        summary = json.loads((self.out / "summary.json").read_bytes())
        for path, digest in probe.CASES.values():
            self.assertEqual(probe.sha((self.out / path).read_bytes()), digest)
        for path in self.out.rglob("*"):
            if path.is_file():
                self.assertNotIn(MARKER.encode(), path.read_bytes())
        self.assertNotIn(MARKER, self.stdout.getvalue() + self.stderr.getvalue())
        return rows, summary

    @staticmethod
    def response(code, data, remaining=0):
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.status = code
        response.length = remaining
        response.read.return_value = data
        return response

    def test_offline(self):
        with patch.object(probe.os, "environ", Mock(get=Mock(side_effect=AssertionError))):
            self.assertEqual(self.execute("offline"), 0)
        self.https.assert_not_called()
        rows, summary = self.read()
        self.assertEqual(summary, dict(schema=1, mode="offline", planned=18, attempted=18,
                                       succeeded=18, failed=0, complete=True))
        order = ["P1"] + ["D1", "D2", "D3"] * 5 + ["P1", "P1"]
        self.assertEqual([row["case"] for row in rows], order)
        for seq, row in enumerate(rows, 1):
            case = row["case"]
            data = probe.simulate(case, seq)[1]
            self.assertEqual((row["mode"], row["seq"], row["repeat"]),
                             ("offline", seq, order[:seq].count(case)))
            self.assertEqual((row["request_file"], row["request_sha256"]), probe.CASES[case])
            self.assertEqual(row["response_sha256"], probe.sha(data))
            self.assertEqual(row["logprobs_state"], "present" if case == "P1" else "absent")
            self.assertIs(row["flag_valid"], True if case == "P1" else None)
        with self.assertRaises(FileExistsError):
            self.execute("offline")

    def test_live_requires_key_and_intact_inputs(self):
        for key in ("", "bad\nvalue"):
            self.env["SOPHNET_API_KEY"] = key
            self.assertEqual(self.execute(), 2)
        self.env["SOPHNET_API_KEY"] = MARKER
        with patch.object(Path, "read_bytes", return_value=b"{}"):
            self.assertEqual(self.execute(), 2)
        self.https.assert_not_called()
        self.assertFalse(self.out.exists())

    def test_no_redirect_or_retry(self):
        for code in (301, 307, 401, 402, 403, 429, 503):
            with self.subTest(code=code):
                self.out = self.out.parent / str(code)
                self.https.reset_mock()
                self.connection.getresponse.return_value = self.response(code, MARKER.encode())
                self.assertEqual(self.execute(), 1)
                rows, summary = self.read()
                self.assertEqual(len(rows), 1)
                self.assertFalse(summary["complete"])
                self.assertEqual(rows[0]["status"], "http_error")
                self.assertEqual(rows[0]["http_status"], code)
                self.assertEqual(rows[0]["response_sha256"], probe.sha(MARKER.encode()))
                self.https.assert_called_once_with("www.sophnet.com", 443, timeout=120)
                self.connection.request.assert_called_once()
                args = self.connection.request.call_args.args
                self.assertEqual(args[:2], ("POST", "/api/open-apis/v1/chat/completions"))
                self.assertEqual(args[2], (self.out / "cases/chatprob-p1.json").read_bytes())
                self.connection.close.assert_called_once()

    def test_partial_failure_and_redaction(self):
        message = {"content": MARKER, "reasoning_content": MARKER}
        probs = {"content": [{"token": MARKER, "top_logprobs": [{"token": MARKER}]}]}
        choice = {"message": message, "finish_reason": MARKER, "logprobs": probs}
        data = probe.encode({"id": MARKER, "model": MARKER, "choices": [choice],
                             "usage": {"prompt_tokens": MARKER, "completion_tokens": True}})
        self.connection.getresponse.side_effect = [
            self.response(200, data), TimeoutError(MARKER),
        ]
        self.assertEqual(self.execute(), 1)
        rows, summary = self.read()
        self.assertEqual(summary, dict(schema=1, mode="live", planned=18, attempted=2,
                                       succeeded=1, failed=1, complete=False))
        self.assertEqual(self.connection.request.call_count, 2)
        good, bad = rows
        self.assertEqual(good.keys(), bad.keys())
        self.assertEqual(good["status"], "ok")
        for field in ("content_sha256", "reasoning_sha256", "request_id_sha256"):
            self.assertEqual(good[field], probe.sha(MARKER.encode()))
        for field in ("response_model", "finish_reason"):
            self.assertEqual(good[field], "other")
        self.assertIsNone(good["prompt_tokens"])
        self.assertIsNone(good["completion_tokens"])
        self.assertEqual(good["top_logprobs_count"], 1)
        self.assertEqual(bad["status"], "transport_error")
        self.assertEqual(bad["logprobs_state"], "unavailable")
        self.assertIsNone(bad["response_sha256"])

    def test_invalid_or_incomplete(self):
        cases = [
            (MARKER.encode(), 0, "invalid_response"),
            (b'{"choices":[]}', 0, "invalid_response"),
            (b"{}", 42, "transport_error"),
            (b"x" * (probe.MAX_BYTES + 1), 1, "too_large"),
        ]
        for index, (data, remaining, status) in enumerate(cases):
            self.out = self.out.parent / str(index)
            self.connection.getresponse.return_value = self.response(200, data, remaining)
            self.assertEqual(self.execute(), 1)
            rows, summary = self.read()
            self.assertEqual(summary["failed"], 1)
            self.assertEqual(rows[0]["status"], status)
            if status != "invalid_response":
                self.assertIsNone(rows[0]["response_sha256"])

    def test_missing_metrics_stay_missing(self):
        data = b'{"choices":[{"message":{"content":""},"logprobs":null}]}'
        row = probe.metrics(data, "D1")
        self.assertEqual(row["logprobs_state"], "null")
        self.assertEqual(row["content_chars"], 0)
        for field in ("reasoning_chars", "response_model", "finish_reason", "total_tokens",
                      "logprobs_count", "top_logprobs_count", "logprobs_sha256", "flag_valid"):
            self.assertIsNone(row[field])
        for value in ('{"flag":true}', '{"flag":"1"}', '{"flag":1,"more":2}', '[]'):
            self.assertFalse(probe.valid_flag(value))


if __name__ == "__main__":
    unittest.main()
