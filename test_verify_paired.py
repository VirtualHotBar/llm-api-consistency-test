"""Offline tests for the paired plan, failure boundaries and artifact formats."""
import io
import json
import sys
import tarfile
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

import paired
import probe
import verify_paired as vp


def line(value):
    return probe.encode(value) + b"\n"


class VerifyPairedTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.log = io.StringIO()
        self.enterContext(redirect_stdout(self.log))
        self.enterContext(redirect_stderr(self.log))
        self.https = self.enterContext(patch.object(paired.http.client, "HTTPSConnection",
                                                    side_effect=AssertionError("network")))
        self.env = Mock()
        self.env.get.side_effect = AssertionError("credential")
        self.enterContext(patch.object(paired, "os", Mock(environ=self.env, fsync=paired.os.fsync)))

    def tearDown(self):
        self.https.assert_not_called()
        self.env.get.assert_not_called()
        self.assertNotIn("private-marker", self.log.getvalue())

    def collect(self, name="batch", size=18, codes=None, result=0):
        path = self.root / name
        normal = paired.simulate

        def simulate(req):
            code = (codes or {}).get(req["seq"])
            if code is None:
                return normal(req)
            if code == "transport":
                raise TimeoutError("private-marker")
            return code, b"private-marker", probe.sha(b"header")

        with patch.object(paired, "simulate", side_effect=simulate):
            self.assertEqual(paired.run("offline", size, path), result)
        return path

    @staticmethod
    def rows(path):
        return [json.loads(s) for s in (path / "samples.jsonl").read_bytes().splitlines()]

    @staticmethod
    def rewrite(path, rows):
        (path / "samples.jsonl").write_bytes(b"".join(map(line, rows)))

    def reject(self, path, mode="offline", size=18):
        with self.assertRaises((ValueError, TypeError, KeyError)):
            vp.verify(path, mode, size, seal=True)
        self.assertFalse((path / "manifest.json").exists())

    def cli(self, path, *extra):
        args = ["verify_paired.py", str(path), "--mode", "offline", "--size", "18", *extra]
        with patch.object(sys, "argv", args):
            return vp.main()

    def archive(self, path, *, extra=None, omit=None):
        out = self.root / "paired.tar.gz"
        with tarfile.open(out, "w:gz", format=tarfile.USTAR_FORMAT) as tar:
            for p in sorted(path.iterdir()):
                if p.name != omit:
                    tar.add(p, arcname="paired-evidence/" + p.name)
            if extra is not None:
                name, kind, data = extra
                info = tarfile.TarInfo(name)
                info.type = kind
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
        return out

    def test_both_sizes_and_roundtrip(self):
        for size in (18, 48):
            path = self.collect(str(size), size)
            self.assertEqual(probe.sha((path / "plan.json").read_bytes()), vp.PLAN_HASH[size])
            pair = vp.verify(path, "offline", size, seal=True)
            self.assertEqual(len(pair[0]), size)
            self.assertTrue(pair[1]["complete"])
            self.assertEqual(pair, vp.verify(path, "offline", size))
            with self.assertRaises(ValueError):
                vp.verify(path, "offline", size, seal=True)
            tar = self.archive(path)
            self.assertEqual(pair, vp.verify(tar, "offline", size))
            with self.assertRaises(ValueError):
                vp.verify(tar, "live", size)
            with self.assertRaises(ValueError):
                vp.verify(tar, "offline", size, seal=True)

    def test_plan_restricted_parameters_and_order(self):
        path = self.collect()
        plan_file = path / "plan.json"
        saved = plan_file.read_bytes()
        for field, value in (("model", "other"), ("temperature", 0.3), ("max_tokens", 512),
                             ("messages", [{"role": "user", "content": "private-marker"}])):
            with self.subTest(field=field):
                p = json.loads(saved)
                r = p["requests"][0]
                r["body"][field] = value
                r["request_sha256"] = probe.sha(probe.encode(r["body"]))
                plan_file.write_bytes(line(p))
                self.reject(path)
        p = json.loads(saved)
        p["requests"].reverse()
        plan_file.write_bytes(line(p))
        self.reject(path)
        plan_file.write_bytes(saved.rstrip())
        self.reject(path)

    def test_mode_and_size(self):
        path = self.collect()
        for mode, size in (("live", 18), ("other", 18), ("offline", 48), ("offline", 17)):
            self.reject(path, mode, size)
        rows = self.rows(path)
        rows[1]["mode"] = "live"
        self.rewrite(path, rows)
        self.reject(path)
        self.reject(path, "live")

    def test_sample_order_count_and_summary(self):
        path = self.collect()
        rows = self.rows(path)
        for edit in ([], rows[:-1], rows + rows[:1], rows[::-1], rows[1:], rows[:1] + rows[:-1]):
            with self.subTest(count=len(edit)):
                self.rewrite(path, edit)
                self.reject(path)
        self.rewrite(path, rows)
        summary = path / "summary.json"
        saved = json.loads(summary.read_bytes())
        for field, value in (("attempted", 19), ("succeeded", 0), ("failed", 18),
                             ("complete", 1), ("schema", True), ("mode", "live")):
            summary.write_bytes(line({**saved, field: value}))
            self.reject(path)

    def test_field_scope_and_types(self):
        path = self.collect()
        rows = self.rows(path)
        for field, value in (("extra", "private-marker"), ("seq", True), ("round", 1.0),
                             ("arm", "m3_top5"), ("case", "D1"), ("request_sha256", "f"*64),
                             ("response_sha256", "not-a-hash"), ("x_request_id_sha256", 12),
                             ("prompt_tokens", True), ("elapsed_ms", -1), ("response_model", "unknown"),
                             ("finish_reason", "private-marker"), ("started_at", "2026-02-29T00:00:00Z")):
            with self.subTest(field=field):
                self.rewrite(path, [{**rows[0], field: value}] + rows[1:])
                self.reject(path)

    def test_400_and_422_are_observations(self):
        path = self.collect(codes={1: 400, 8: 422, 18: 400})
        rows, summary = vp.verify(path, "offline", 18, seal=True)
        self.assertEqual(summary, dict(schema=2, mode="offline", planned=18, attempted=18,
                                       succeeded=15, failed=3, complete=True))
        for i, status in ((0, 400), (7, 422), (17, 400)):
            self.assertEqual(rows[i]["http_status"], status)
            self.assertEqual(rows[i]["response_sha256"], probe.sha(b"private-marker"))
            self.assertEqual(rows[i]["x_request_id_sha256"], probe.sha(b"header"))
        self.assertEqual(self.cli(path), 0)
        short = self.collect("short", codes={1: 400})
        self.rewrite(short, self.rows(short)[:1])
        # A consistent recount does not make a premature stop after 400 acceptable.
        (short / "summary.json").write_bytes(line(dict(schema=2, mode="offline", planned=18,
                                                       attempted=1, succeeded=0, failed=1, complete=False)))
        self.reject(short)

    def test_fatal_cutoff(self):
        for n, code in enumerate((500, 401, 402, 403, 429, 503, 200, "transport")):
            with self.subTest(code=code):
                path = self.collect(str(n), codes={1: 400, 3: code}, result=1)
                self.assertEqual(self.cli(path, "--seal"), 0)
                rows, summary = vp.verify(path, "offline", 18)
                self.assertEqual((len(rows), summary["succeeded"], summary["failed"]), (3, 1, 2))
                self.assertFalse(summary["complete"])
                self.assertEqual(self.cli(path), 1)
        last = self.collect("last", codes={18: 500}, result=1)
        self.assertFalse(vp.verify(last, "offline", 18, seal=True)[1]["complete"])

    def test_no_samples_after_500(self):
        path = self.collect(codes={1: 400})
        rows = self.rows(path)
        rows[0]["http_status"] = 500
        self.rewrite(path, rows)
        self.reject(path)

    def test_directory_scope_and_manifest(self):
        path = self.collect()
        (path / "unexpected").write_text("private-marker")
        self.reject(path)
        normal = self.collect("normal")
        vp.verify(normal, "offline", 18, seal=True)
        manifest = normal / "manifest.json"
        manifest.write_bytes(manifest.read_bytes().replace(b'"offline"', b'"live"'))
        self.assertEqual(self.cli(normal), 2)

    def test_archive_scope_and_corruption(self):
        path = self.collect()
        vp.verify(path, "offline", 18, seal=True)
        self.assertEqual(self.cli(self.archive(path)), 0)
        name = "paired-evidence/plan.json"
        for filename, kind, data in [
                ("paired-evidence/other", tarfile.REGTYPE, b"private-marker"),
                (name, tarfile.REGTYPE, (path / "plan.json").read_bytes()),
                ("paired-evidence/nested/plan.json", tarfile.REGTYPE, b"x")]:
            self.assertEqual(self.cli(self.archive(path, extra=(filename, kind, data))), 2)
        self.assertEqual(self.cli(self.archive(path, omit="summary.json")), 2)
        for kind, data in [(tarfile.SYMTYPE, b""), (tarfile.REGTYPE, b"x" * (vp.LIMIT + 1))]:
            self.assertEqual(self.cli(self.archive(path, omit="plan.json", extra=(name, kind, data))), 2)
        arc = self.archive(path)
        compressed = arc.read_bytes()
        for broken in (b"wrong format", compressed[:len(compressed)//2]):
            arc.write_bytes(broken)
            self.assertEqual(self.cli(arc), 2)

    def test_gzip_footer(self):
        path = self.collect()
        vp.verify(path, "offline", 18, seal=True)
        arc = self.archive(path)
        data = arc.read_bytes()
        self.assertEqual(self.cli(arc), 0)
        bad_crc = data[:-8] + bytes([data[-8] ^ 1]) + data[-7:]
        for label, broken in (("short", data[:-1]), ("missing", data[:-8]), ("crc", bad_crc)):
            with self.subTest(label=label):
                arc.write_bytes(broken)
                self.assertEqual(self.cli(arc), 2)

    def test_derived_fields_match_collection(self):
        path = self.collect()
        rows = self.rows(path)
        cases = [(0, {"response_bytes": 0}), (0, {"flag_valid": None}),
                 (0, {"reasoning_sha256": None}), (0, {"logprobs_count": 3}),
                 (0, {"top_logprobs_count": 1}), (3, {"logprobs_sha256": None}),
                 (3, {"logprobs_state": "null"})]
        for i, fields in cases:
            with self.subTest(fields=fields):
                mutated = rows.copy()
                mutated[i] = {**rows[i], **fields}
                self.rewrite(path, mutated)
                self.reject(path)
        for code, field, value in ((400, "completion_tokens", 1), (422, "content_chars", 1),
                                   ("transport", "x_request_id_sha256", "0"*64)):
            with self.subTest(code=code):
                failed = self.collect(str(code), codes={1: code}, result=int(code == "transport"))
                records = self.rows(failed)
                records[0][field] = value
                self.rewrite(failed, records)
                self.reject(failed)


if __name__ == "__main__":
    unittest.main()
