"""install.sh stops early on macOS older than 12 (no prebuilt pyarrow there), with a clear message."""

import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run_check(version: str) -> subprocess.CompletedProcess:
    """Run install.sh's opening lines up to the Python lookup, with fake `uname` and `sw_vers`."""
    text = (ROOT / "install.sh").read_text(encoding="utf-8")
    head = text[text.index('ROOT="$('):text.index('PYTHON_BIN=""')] + 'echo "passed"\n'
    with tempfile.TemporaryDirectory() as folder:
        for name, output in (("uname", "Darwin"), ("sw_vers", version)):
            tool = Path(folder) / name
            tool.write_text(f"#!/bin/sh\necho {output}\n")
            tool.chmod(tool.stat().st_mode | stat.S_IEXEC)
        script = Path(folder) / "head.sh"
        script.write_text(head)
        env = {**os.environ, "PATH": f"{folder}:{os.environ['PATH']}"}
        return subprocess.run(["bash", str(script)], capture_output=True, text=True, env=env, cwd=ROOT)


@unittest.skipIf(os.name == "nt", "bash script")
class MacOSMinimumTests(unittest.TestCase):
    def test_old_macos_stops_with_a_message(self):
        finished = run_check("10.14.6")
        self.assertEqual(finished.returncode, 1)
        self.assertIn("needs macOS 12 (Monterey) or later; this Mac has macOS 10.14.6", finished.stdout)

    def test_macos_12_and_later_go_on(self):
        for version in ("12.0", "13.7.1", "26.1"):
            self.assertIn("passed", run_check(version).stdout, version)


if __name__ == "__main__":
    unittest.main()
