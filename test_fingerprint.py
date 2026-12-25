"""Offline collector tests. Every HTTPS connection and environment lookup is mocked."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, call, patch

import fingerprint as fp


MARKER = "private-fixture-must-not-appear"
ENDPOINTS = {
    "minimax": ("api.minimax.cn", "/v1/chat/completions", "MINIMAX_API_KEY"),
    "sophnet": ("www.sophnet.com", "/api/open-apis/v1/chat/completions", "SOPHNET_API_KEY"),
}


def response(status, data, remaining=0):
    reply = MagicMock(status=status, length=remaining)
    reply.__enter__.return_value = reply
    reply.read.return_value = data
    reply.getheader.return_value = MARKER
    return reply


def completion(content='{"flag":1}', **choice):
    choice.setdefault("message", {"content": content})
    return fp.encode({"choices": [choice]})


class FingerprintTests(unittest.TestCase):
    def setUp(self):
        self.requests = fp.frozen_plan()["requests"]
        self.by_case = {r["case"]: r for r in self.requests}
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.keys = {}
        self.lookup = self.enterContext(patch.object(fp.os, "getenv", side_effect=self.keys.get))
        self.https = self.enterContext(patch.object(fp.http.client, "HTTPSConnection", autospec=True))
        self.conn = self.https.return_value

    def collect(self, mode, provider, expected):
        out = self.root / provider
        log = StringIO()
        with redirect_stdout(log), redirect_stderr(log):
            self.assertEqual(fp.run(mode, provider, out), expected)
        self.assertEqual({p.name for p in out.iterdir()}, {"plan.json", "samples.jsonl", "summary.json"})
        for p in out.iterdir():
            self.assertNotIn(MARKER.encode(), p.read_bytes())
        self.assertNotIn(MARKER, log.getvalue())
        rows = [json.loads(line) for line in (out / "samples.jsonl").read_bytes().splitlines()]
        summary = json.loads((out / "summary.json").read_bytes())
        self.assertEqual(summary, json.loads(log.getvalue()))
        self.assertEqual(summary["attempted"], len(rows))
        self.assertEqual(summary["complete"], expected == 0)
        return rows, summary

    def sample(self, data, status=200, case="P1-M4", remaining=0):
        reply = response(status, data, remaining)
        self.conn.getresponse.return_value = reply
        row = fp.sample("live", "minimax", self.by_case[case], MARKER)
        reply.read.assert_called_once_with(fp.MAX_BYTES + 1)
        self.assertNotIn(MARKER.encode(), fp.encode(row))
        return row

    def test_live_requests_use_fixed_https_targets_and_identical_bodies(self):
        bodies = []
        for provider, (host, path, env) in ENDPOINTS.items():
            self.https.reset_mock()
            self.keys.clear()
            self.keys[env] = MARKER + provider
            self.conn.getresponse.side_effect = [response(*fp.simulate(r)[:2]) for r in self.requests]
            rows, summary = self.collect("live", provider, 0)
            self.assertEqual((len(rows), summary["succeeded"], summary["failed"]), (24, 23, 1))
            self.assertEqual(rows[-1]["error_code"], "2013")
            self.assertEqual(self.https.call_args_list, [call(host, 443, timeout=120)] * 24)
            self.assertEqual(self.conn.close.call_count, 24)
            headers = {"Content-Type": "application/json", "Authorization": "Bearer " + self.keys[env]}
            sent = [fp.encode(r["body"]) for r in self.requests]
            self.assertEqual(self.conn.request.call_args_list,
                             [call("POST", path, body, headers=headers) for body in sent])
            received = [c.args[2] for c in self.conn.request.call_args_list]
            self.assertEqual([fp.sha(b) for b in received], [r["request_sha256"] for r in rows])
            bodies.append(received)
        self.assertEqual(bodies[0], bodies[1])

    def test_offline_uses_no_credentials_or_connections(self):
        rows, _ = self.collect("offline", "sophnet", 0)
        self.assertEqual(len(rows), 24)
        self.lookup.assert_not_called()
        self.https.assert_not_called()

    def test_reject_missing_mixed_or_invalid_keys_before_sampling(self):
        for provider, (_, _, own) in ENDPOINTS.items():
            other = next(v[2] for v in ENDPOINTS.values() if v[2] != own)
            for env in ({}, {other: MARKER}, {own: MARKER, other: MARKER},
                        {own: " "}, {own: "x\r\ny"}, {own: "é"}):
                self.keys.clear()
                self.keys.update(env)
                out = self.root / provider
                self.assertEqual(fp.run("live", provider, out), 2)
                self.assertFalse(out.exists())
        self.https.assert_not_called()

    def test_reject_target_override_and_changed_bytes(self):
        with self.assertRaises(ValueError):
            fp.run("live", "https://example.invalid/", self.root / "bad")
        changed = dict(self.requests[0], body={"stream": True})
        with self.assertRaises(ValueError):
            fp.sample("live", "minimax", changed, MARKER)
        with patch.object(fp, "plan_record", return_value={"requests": [changed]}):
            with self.assertRaises(ValueError):
                fp.frozen_plan()
        self.https.assert_not_called()

    def test_existing_evidence_cannot_be_overwritten(self):
        out = self.root / "existing"
        out.mkdir()
        original = out / "plan.json"
        original.write_bytes(b"preserve")
        self.keys["SOPHNET_API_KEY"] = MARKER
        with self.assertRaises(FileExistsError):
            fp.run("live", "sophnet", out)
        self.assertEqual(original.read_bytes(), b"preserve")
        self.https.assert_not_called()

    def test_http_error_classification_without_following_redirects(self):
        for status in (301, 302, 307, 308, 400, 401, 403, 422, 429, 503):
            with self.subTest(status=status):
                self.https.reset_mock()
                row = self.sample(b"<html>proxy</html>", status)
                self.assertEqual((row["status"], row["http_status"], row["error_code"]),
                                 ("http_error", status, "other"))
                self.assertEqual(fp.observed(row), status in (400, 422))
                self.conn.request.assert_called_once()
                self.conn.close.assert_called_once()

    def test_2013_as_http_or_api_error_and_other_codes(self):
        for obj in ({"base_resp": {"status_code": 2013, "status_msg": MARKER}},
                    {"error": {"code": "2013", "message": MARKER}}):
            for status in (200, 400, 422, 429):
                row = self.sample(fp.encode(obj), status)
                self.assertEqual(row["status"], "api_error" if status == 200 else "http_error")
                self.assertEqual(row["error_code"], "2013")
                self.assertEqual(fp.observed(row), status != 429)
        row = self.sample(fp.encode({"error": {"code": MARKER}}))
        self.assertEqual((row["status"], row["error_code"]), ("api_error", "other"))
        self.assertFalse(fp.observed(row))

    def test_non_streaming_plan_rejects_sse_or_malformed_responses(self):
        self.assertTrue(all(r["body"]["stream"] is False for r in self.requests))
        for payload in (b'data: {"choices":[]}\n\ndata: [DONE]\n\n', b'\xff', b'{', b'null',
                        b'{"choices":[]}', b'{"choices":[{"message":{}}]}', completion(content=1)):
            with self.subTest(payload=payload):
                row = self.sample(payload)
                self.assertEqual(row["status"], "invalid_response")
                self.assertFalse(fp.observed(row))
                self.assertEqual(row["response_sha256"], fp.sha(payload))

    def test_oversize_or_incomplete_body_and_transport_exception(self):
        with patch.object(fp, "MAX_BYTES", 8):
            row = self.sample(b"123456789")
            self.assertEqual(row["status"], "too_large")
            self.assertIsNone(row["response_sha256"])
        row = self.sample(b"{}", remaining=1)
        self.assertEqual(row["status"], "transport_error")
        self.conn.request.side_effect = TimeoutError(MARKER)
        row = fp.sample("live", "sophnet", self.requests[0], MARKER)
        self.assertEqual(row["status"], "transport_error")
        self.assertNotIn(MARKER.encode(), fp.encode(row))
        self.assertEqual(self.conn.close.call_count, 3)

    def test_private_text_ids_and_unknown_labels_are_never_published(self):
        msg = {"content": MARKER, "reasoning_content": MARKER}
        data = fp.encode({"model": MARKER, "id": MARKER, "choices": [
            {"finish_reason": MARKER, "message": msg, "logprobs": {"content": [
                {"token": MARKER, "logprob": -2}]}}]})
        row = self.sample(data)
        self.assertEqual(row["status"], "ok")
        for field in ("request_id", "x_request_id", "content", "reasoning"):
            self.assertEqual(row[field + "_sha256"], fp.sha(MARKER.encode()))
        self.assertEqual((row["response_model"], row["finish_reason"]), ("other", "other"))

    def test_probability_presence_and_validity_are_distinct(self):
        self.assertEqual(self.sample(completion())["logprobs_state"], "absent")
        self.assertEqual(self.sample(completion(logprobs=None))["logprobs_state"], "null")
        for lp, valid in ((-0.25, True), (0, True), (1, False), (False, False), ("-1", False)):
            entries = [{"logprob": lp, "top_logprobs": [{"logprob": -1}, {"logprob": -2}]}]
            row = self.sample(completion(logprobs={"content": entries}), case="P2-M4")
            self.assertEqual((row["logprobs_state"], row["logprobs_count"], row["top_logprobs_count"]),
                             ("present", 1, 2))
            self.assertEqual(row["logprobs_sha256"], fp.sha(fp.encode(entries)))
            self.assertIs(row["probability_valid"], valid)
        self.assertFalse(self.sample(completion(logprobs={"content": []}))["probability_valid"])

    def test_strict_flag_and_tool_json(self):
        for flag, valid in (('{"flag":1}', True), ('{"flag":true}', False),
                            ('{"flag":0,"flag":1}', False), ('{"flag":1,"extra":0}', False)):
            row = self.sample(completion(flag), case="J1-M3")
            self.assertIs(row["flag_valid"], valid)
        for args, valid in (('{"value":17,"station":"A7"}', True),
                            ('{"value":17.0,"station":"A7"}', False),
                            ('{"value":17,"station":"B8","station":"A7"}', False), ("{", False)):
            fn = {"name": "record_reading", "arguments": args}
            msg = {"content": None, "tool_calls": [{"type": "function", "function": fn}]}
            row = self.sample(completion(message=msg, finish_reason="tool_calls"), case="T1-M4")
            self.assertEqual((row["tool_count"], row["tool_name_valid"]), (1, True))
            self.assertIs(row["tool_args_valid"], valid)

    def test_tool_metrics_reject_wrong_function_and_multiple_calls(self):
        call_spec = {"type": "function", "function": {"name": MARKER, "arguments": "{}"}}
        for count in (1, 2):
            msg = {"content": None, "tool_calls": [call_spec] * count}
            row = self.sample(completion(message=msg, finish_reason="tool_calls"), case="T1-M3")
            self.assertEqual(row["tool_count"], count)
            self.assertFalse(row["tool_name_valid"])
            self.assertFalse(row["tool_args_valid"])

    def test_non_observation_stops_exactly_at_first_failure_even_on_last_sample(self):
        for provider, n in (("minimax", 3), ("sophnet", 24)):
            self.https.reset_mock()
            self.keys.clear()
            self.keys[ENDPOINTS[provider][2]] = MARKER
            replies = [response(200, completion()) for _ in range(n - 1)]
            replies.append(response(503, fp.encode({"error": {"message": MARKER}})))
            self.conn.getresponse.side_effect = replies
            rows, summary = self.collect("live", provider, 1)
            self.assertEqual([r["seq"] for r in rows], list(range(1, n + 1)))
            self.assertEqual(self.conn.request.call_count, n)
            self.assertEqual(rows[-1]["status"], "http_error")
            self.assertEqual((summary["succeeded"], summary["failed"]), (n - 1, 1))


if __name__ == "__main__":
    unittest.main()
