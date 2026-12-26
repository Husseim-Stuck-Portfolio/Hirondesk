"""Progress bar and time-left estimates for long tasks."""

from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from application_autopilot import progress_estimates  # noqa: E402


class EstimateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_no_runs_means_no_estimate(self):
        self.assertEqual(progress_estimates.typical_seconds("draft", self.dir), (None, 0))

    def test_typical_time_is_the_median_of_the_last_runs(self):
        for seconds in (100, 300, 200):
            progress_estimates.record_duration("draft", seconds, self.dir)
        self.assertEqual(progress_estimates.typical_seconds("draft", self.dir), (200, 3))

    def test_only_the_last_runs_are_kept(self):
        for seconds in range(1, progress_estimates.KEEP + 6):
            progress_estimates.record_duration("scan", seconds, self.dir)
        typical, runs = progress_estimates.typical_seconds("scan", self.dir)
        self.assertEqual(runs, progress_estimates.KEEP)
        self.assertGreater(typical, 5)

    def test_a_broken_file_does_not_stop_the_task(self):
        (self.dir / progress_estimates.ESTIMATES_FILE).write_text("{not json", encoding="utf-8")
        self.assertEqual(progress_estimates.typical_seconds("draft", self.dir), (None, 0))
        progress_estimates.record_duration("draft", 60, self.dir)
        self.assertEqual(progress_estimates.typical_seconds("draft", self.dir), (60, 1))

    def test_time_left_follows_the_pace_so_far(self):
        self.assertEqual(progress_estimates.remaining_seconds(2, 6, 20.0), 40.0)

    def test_before_the_first_step_earlier_runs_give_the_estimate(self):
        self.assertEqual(progress_estimates.remaining_seconds(0, 4, 2.0, typical_step=5.0), 18.0)
        self.assertIsNone(progress_estimates.remaining_seconds(0, 4, 2.0))

    def test_durations_read_like_a_person_would_say_them(self):
        self.assertEqual(progress_estimates.describe(4), "a few seconds")
        self.assertEqual(progress_estimates.describe(38), "about 40 s")
        self.assertEqual(progress_estimates.describe(170), "about 3 min")


class DraftWorkerTests(unittest.TestCase):
    def test_a_finished_draft_is_remembered_for_the_next_estimate(self):
        from application_autopilot import draft_queue

        with tempfile.TemporaryDirectory() as folder:
            started = (datetime.now(timezone.utc) - timedelta(minutes=4)).isoformat(timespec="seconds")
            draft_queue._record_draft_duration({"started_at": started}, folder)
            typical, runs = progress_estimates.typical_seconds("draft", folder)
        self.assertEqual(runs, 1)
        self.assertAlmostEqual(typical, 240, delta=5)


class BarTests(unittest.TestCase):
    def test_bar_shows_the_step_and_the_time_left(self):
        from streamlit.testing.v1 import AppTest

        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "bar.py"
            script.write_text(
                "import sys\n"
                f"sys.path.insert(0, {str(Path(__file__).resolve().parents[1] / 'src')!r})\n"
                "from application_autopilot.web_progress import StepProgress\n"
                f"progress = StepProgress('Searching job sources', 3, task='demo', directory={folder!r})\n"
                "progress.advance('Arbeitnow · Data Analyst')\n"
                "import time\n"
                "time.sleep(0.1)  # longer than one tick of the Windows clock, so the step takes measurable time\n"
                "import streamlit as st\n"
                "st.session_state['text'] = progress.text('Arbeitnow · Data Analyst')\n"
                "progress.finish()\n",
                encoding="utf-8",
            )
            app = AppTest.from_file(str(script), default_timeout=30)
            app.run()
            self.assertFalse(app.exception)
            self.assertTrue(app.session_state["text"].startswith("Searching job sources · step 1 of 3 · Arbeitnow · Data Analyst"))
            self.assertEqual(progress_estimates.typical_seconds("demo", folder)[1], 1)


if __name__ == "__main__":
    unittest.main()
