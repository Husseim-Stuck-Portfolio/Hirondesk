"""Apply now: failed runs can be cleared, one role or all at once."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from application_autopilot import apply_session  # noqa: E402

STATES = {1: "error", 2: "stopped", 3: "cancelled", 4: "skipped", 5: "paused_questions", 6: "applied", 7: "uncertain", 8: "running"}


class ClearFailedRunsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        for job_id, state in STATES.items():
            apply_session.set_progress(job_id, state, f"fictional {state}", self.dir)

    def tearDown(self):
        self.tmp.cleanup()

    def _left(self) -> dict[int, str]:
        return {int(key): value["state"] for key, value in apply_session.load_progress(self.dir).items()}

    def test_all_failed_runs_are_cleared(self):
        self.assertEqual(apply_session.clear_failed(self.dir), 5)
        self.assertEqual(self._left(), {6: "applied", 7: "uncertain", 8: "running"})

    def test_one_role_can_be_cleared(self):
        self.assertEqual(apply_session.clear_failed(self.dir, job_ids=[2]), 1)
        self.assertNotIn(2, self._left())
        self.assertIn(1, self._left())

    def test_applied_uncertain_and_running_roles_are_never_cleared(self):
        self.assertEqual(apply_session.clear_failed(self.dir, job_ids=[6, 7, 8]), 0)
        self.assertEqual(len(self._left()), len(STATES))

    def test_nothing_to_clear(self):
        with tempfile.TemporaryDirectory() as empty:
            self.assertEqual(apply_session.clear_failed(empty), 0)


if __name__ == "__main__":
    unittest.main()
