"""Offline, real tar.gz round trips for the fixed-plan evidence validator."""
from contextlib import redirect_stderr, redirect_stdout
from io import BytesIO, StringIO
import json
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

import fingerprint as fp
import verify_fingerprint as vf


OK = (200, b'{"choices":[{"message":{"content":"ok"}}]}', None)
MEMBERS = ("plan.json", "samples.jsonl", "summary.json", "manifest.json")


class VerifyFingerprintTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.keys = {}
        self.enterContext(patch.object(fp.os, "getenv", side_effect=self.keys.get))
        self.network = self.enterContext(patch.object(fp.http.client, "HTTPSConnection"))
        self.addCleanup(self.network.assert_not_called)

    def collect(self, provider, replies=None, expected=0):
        folder = self.root / provider
        mode = "offline" if replies is None else "live"
        self.keys.clear()
        if replies is not None:
            self.keys[fp.TARGETS[provider][2]] = "stub"
        with patch.object(fp, "post", side_effect=replies) as post, redirect_stdout(StringIO()):
            self.assertEqual(fp.run(mode, provider, folder), expected)
            self.assertEqual(post.call_count, len(replies or []))
        return folder

    def archive(self, folder, members=MEMBERS):
        path = self.root / f"fingerprint-{folder.name}.tar.gz"
        with tarfile.open(path, "w:gz", format=tarfile.USTAR_FORMAT) as tar:
            for name in members:
                data = (folder / name).read_bytes()
                info = tarfile.TarInfo("evidence/" + name)
                info.size = len(data)
                tar.addfile(info, BytesIO(data))
        return path

    def cli(self, path, provider="minimax", mode="live", seal=False):
        argv = ["verify_fingerprint.py", "--mode", mode, "--provider", provider]
        if seal:
            argv.append("--seal")
        log = StringIO()
        with patch.object(sys, "argv", argv + [str(path)]), redirect_stdout(log), redirect_stderr(log):
            code = vf.main()
        self.assertNotIn("private-message", log.getvalue())
        return code

    def test_sealed_offline_archives_do_not_survive_provider_or_mode_swaps(self):
        paths = {}
        for provider, endpoint in (
            ("minimax", "https://api.minimax.cn/v1/chat/completions"),
            ("sophnet", "https://www.sophnet.com/api/open-apis/v1/chat/completions"),
        ):
            folder = self.collect(provider)
            expected = vf.verify(folder, "offline", provider, seal=True)
            manifest = json.loads((folder / "manifest.json").read_bytes())
            self.assertEqual(manifest["endpoint"], endpoint)
            self.assertEqual(set(manifest["files"]), set(MEMBERS[:-1]))
            paths[provider] = self.archive(folder)
            rows, summary = vf.verify(paths[provider], "offline", provider)
            self.assertEqual((rows, summary), expected)
            self.assertEqual((len(rows), summary["succeeded"], summary["complete"]), (24, 23, True))
            self.assertEqual(self.cli(paths[provider], provider, "offline"), 0)
            self.assertEqual(self.cli(paths[provider], provider, "live"), 2)
            self.assertEqual(self.cli(folder, provider, "offline", seal=True), 2)
        a, b = paths.values()
        original = a.read_bytes()
        a.write_bytes(b.read_bytes())
        b.write_bytes(original)
        for provider, path in paths.items():
            self.assertEqual(self.cli(path, provider, "offline"), 2)

    def test_archive_tamper_rejected_for_each_member(self):
        folder = self.collect("minimax")
        vf.verify(folder, "offline", "minimax", seal=True)
        for name in MEMBERS:
            with self.subTest(member=name):
                file = folder / name
                original = file.read_bytes()
                if name == "samples.jsonl":
                    first, rest = original.split(b"\n", 1)
                    row = json.loads(first)
                    row["elapsed_ms"] += 1
                    file.write_bytes(vf.canonical(row) + rest)
                else:
                    value = json.loads(original)
                    value["schema"] += 1
                    file.write_bytes(vf.canonical(value))
                self.assertEqual(self.cli(self.archive(folder), mode="offline"), 2)
                file.write_bytes(original)

    def test_archive_requires_four_unique_members_and_valid_gzip(self):
        folder = self.collect("minimax")
        vf.verify(folder, "offline", "minimax", seal=True)
        (folder / "extra").write_bytes(b"private-message")
        for members in (MEMBERS[:-1], MEMBERS + ("extra",), MEMBERS + ("summary.json",)):
            with self.subTest(members=members):
                self.assertEqual(self.cli(self.archive(folder, members), mode="offline"), 2)
        archive = self.archive(folder)
        archive.write_bytes(archive.read_bytes()[:-4])
        self.assertEqual(self.cli(archive, mode="offline"), 2)

    def test_2013_and_observed_http_errors_are_complete_in_mock_live_archive(self):
        replies = [
            (200, b'{"base_resp":{"status_code":2013}}', None),
            (200, b'{"error":{"code":"2013","message":"private-message"}}', None),
            (400, b'{"error":{"code":2013}}', None),
            (422, b'not JSON', None),
        ] + [OK] * 20
        folder = self.collect("sophnet", replies)
        self.assertEqual(self.cli(folder, "sophnet", seal=True), 0)
        path = self.archive(folder)
        rows, summary = vf.verify(path, "live", "sophnet")
        self.assertEqual([r["status"] for r in rows[:4]], ["api_error"] * 2 + ["http_error"] * 2)
        self.assertEqual([r["error_code"] for r in rows[:4]], ["2013"] * 3 + ["other"])
        self.assertEqual((summary["succeeded"], summary["failed"], summary["complete"]), (20, 4, True))
        self.assertNotIn(b"private-message", (folder / "samples.jsonl").read_bytes())
        self.assertEqual(self.cli(path, "sophnet"), 0)

    def test_partial_api_failure_seals_but_reports_incomplete_even_on_last_row(self):
        error = (200, b'{"error":{"code":"other","message":"private-message"}}', None)
        for provider, n in (("minimax", 2), ("sophnet", 24)):
            folder = self.collect(provider, [OK] * (n - 1) + [error], expected=1)
            self.assertEqual(self.cli(folder, provider, seal=True), 0)
            path = self.archive(folder)
            rows, summary = vf.verify(path, "live", provider)
            self.assertEqual((len(rows), rows[-1]["status"], rows[-1]["error_code"]), (n, "api_error", "other"))
            self.assertFalse(summary["complete"])
            self.assertEqual(self.cli(path, provider), 1)

    def test_terminal_transport_and_invalid_json_are_sealable(self):
        for provider, failure, status in (
            ("minimax", TimeoutError("private-message"), "transport_error"),
            ("sophnet", (200, b'{', None), "invalid_response"),
        ):
            folder = self.collect(provider, [failure], expected=1)
            vf.verify(folder, "live", provider, seal=True)
            rows, summary = vf.verify(self.archive(folder), "live", provider)
            self.assertEqual((rows[0]["status"], summary["attempted"], summary["complete"]), (status, 1, False))

    def test_missing_samples_or_rows_after_failure_prevent_sealing(self):
        folder = self.collect("minimax", [OK, (429, b"{}", None)], expected=1)
        path = folder / "samples.jsonl"
        first, last = path.read_bytes().splitlines(keepends=True)
        for data in (first, first + last + first):
            path.write_bytes(data)
            self.assertEqual(self.cli(folder, seal=True), 2)
            self.assertFalse((folder / "manifest.json").exists())

    def test_success_cannot_claim_missing_content_flags_or_an_impossible_tool_count(self):
        folder = self.collect("minimax")
        path = folder / "samples.jsonl"
        rows = [json.loads(line) for line in path.read_bytes().splitlines()]
        for case, change in (
            ("B0-M4", {"content_chars": None, "content_sha256": None}),
            ("P1-M4", {"content_chars": None, "content_sha256": None, "finish_reason": "length"}),
            ("T1-M4", {"tool_count": 2, "tool_args_valid": False}),
            ("T1-M4", {"tool_count": 2, "tool_name_valid": False}),
        ):
            with self.subTest(case=case, change=change):
                path.write_bytes(b"".join(vf.canonical({**row, **change} if row["case"] == case else row)
                                          for row in rows))
                self.assertEqual(self.cli(folder, mode="offline", seal=True), 2)
                self.assertFalse((folder / "manifest.json").exists())

    def test_altered_row_shape_plan_and_metric_types_prevent_sealing(self):
        folder = self.collect("minimax")
        path = folder / "samples.jsonl"
        first, rest = path.read_bytes().split(b"\n", 1)
        for change in ({"model": "MiniMax-M3"}, {"request_sha256": "0" * 64}, {"seq": True},
                       {"http_status": 503}, {"raw": "private-message"}, {"tool_count": False},
                       {"probability_valid": True}, {"logprobs_state": "unavailable"}):
            with self.subTest(change=change):
                path.write_bytes(vf.canonical({**json.loads(first), **change}) + rest)
                self.assertEqual(self.cli(folder, mode="offline", seal=True), 2)
                self.assertFalse((folder / "manifest.json").exists())


if __name__ == "__main__":
    unittest.main()
