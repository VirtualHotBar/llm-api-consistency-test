"""Offline regression tests for integrity checks and partial evidence."""
import io
import tarfile
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import probe
import verify


class VerifyTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.path = self.root / "evidence"
        self.enterContext(redirect_stdout(io.StringIO()))

    def test_archive(self):
        self.assertEqual(probe.run("offline", self.path), 0)
        verify.verify(self.path, "offline", True)
        arc = self.root / "evidence.tar.gz"
        with tarfile.open(arc, "w:gz") as dst:
            for f in sorted(verify.FILES | {"manifest.json"}):
                dst.add(self.path / f, arcname="evidence/" + f)
        rows, summary = verify.verify(arc, "offline")
        self.assertTrue(summary["complete"])
        self.assertEqual(len(rows), 18)
        with self.assertRaises(ValueError):
            verify.verify(arc, "live")

    def test_modification(self):
        probe.run("offline", self.path)
        verify.verify(self.path, "offline", True)
        samples = self.path / "samples.jsonl"
        samples.write_bytes(samples.read_bytes().replace(b'"content_chars":10', b'"content_chars":12', 1))
        with self.assertRaises(ValueError):
            verify.verify(self.path, "offline")

    def test_unapproved_field(self):
        probe.run("offline", self.path)
        samples = self.path / "samples.jsonl"
        samples.write_bytes(samples.read_bytes().replace(b'{"case"', b'{"answer":"test","case"', 1))
        with self.assertRaises(ValueError):
            verify.verify(self.path, "offline", True)

    def test_partial(self):
        with patch.object(probe, "simulate", return_value=(503, b"service unavailable")):
            self.assertEqual(probe.run("offline", self.path), 1)
        verify.verify(self.path, "offline", True)
        rows, summary = verify.verify(self.path, "offline")
        self.assertFalse(summary["complete"])
        self.assertEqual(len(rows), 1)
        self.assertNotIn(b"service unavailable", (self.path / "samples.jsonl").read_bytes())

    def test_unexpected_file(self):
        probe.run("offline", self.path)
        (self.path / "note").write_text("extra")
        with self.assertRaises(ValueError):
            verify.verify(self.path, "offline", True)
