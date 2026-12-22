"""Tests for check-roadmap.py and check-harness.py (cross-OS Windows/POSIX parity)."""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CHECK_ROADMAP = REPO_ROOT / "scripts" / "check-roadmap.py"
CHECK_HARNESS = REPO_ROOT / "scripts" / "check-harness.py"


class TestCheckScriptsParity(unittest.TestCase):
    def test_check_roadmap_if_present_exits_zero_when_absent(self):
        with tempfile.TemporaryDirectory() as tmp:
            res = subprocess.run(
                [sys.executable, str(CHECK_ROADMAP), "--if-present"],
                cwd=tmp,
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 0, res.stderr)

    def test_check_roadmap_autodetects_docs_roadmap(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "docs" / "ROADMAP.md"
            p.parent.mkdir(parents=True)
            p.write_text("# Roadmap — demo\n\n## Block 1\n- [x] ok\n", encoding="utf-8")
            res = subprocess.run(
                [sys.executable, str(CHECK_ROADMAP)],
                cwd=tmp,
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertNotIn("\\", res.stdout)

    def test_a_roadmap_may_point_to_another_place(self):
        cases = (
            ("The roadmap lives in `~/tracker/demo/ROADMAP.md`.\n", 0),
            ("See [the board](https://example.com/board).\n", 0),
            ("Nothing here yet.\n", 1),
            ("See https://example.com\n\n- [ ] forgotten task\n", 1),
            ("See https://example.com\n\n## Empty block\n", 1),
        )
        for body, expected in cases:
            with self.subTest(body=body), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "ROADMAP.md"
                path.write_text("# Roadmap — demo\n\n" + body, encoding="utf-8")
                res = subprocess.run([sys.executable, str(CHECK_ROADMAP), str(path)], capture_output=True, text=True)
                self.assertEqual(res.returncode, expected, res.stdout + res.stderr)

    def test_check_harness_passes_on_project_harness_repo(self):
        self.assertTrue(CHECK_HARNESS.is_file(), "Missing scripts/check-harness.py")
        res = subprocess.run(
            [sys.executable, str(CHECK_HARNESS), str(REPO_ROOT)],
            capture_output=True,
            text=True,
        )
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_check_harness_detects_crlf_in_shell_scripts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sh = root / "scripts" / "demo.sh"
            sh.parent.mkdir(parents=True)
            sh.write_bytes(b"#!/usr/bin/env bash\r\necho hi\r\n")
            res = subprocess.run(
                [sys.executable, str(CHECK_HARNESS), str(root)],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("CRLF", res.stdout + res.stderr)


if __name__ == "__main__":
    unittest.main()
