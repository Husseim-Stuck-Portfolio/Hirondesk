from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from application_autopilot import role_marks  # noqa: E402
from application_autopilot.views.job_overview import interview_summary, overview_figures  # noqa: E402


def day(days_ago: int) -> str:
    return (date.today() - timedelta(days=days_ago)).isoformat()


class JobOverviewInterviewTests(unittest.TestCase):
    def test_rounds_set_in_the_overview_are_saved_with_their_dates(self):
        with tempfile.TemporaryDirectory() as directory:
            described = role_marks.add_interview(1, on=day(20), stage="Recruiter screen", done=True, note="Asked about SQL", directory=directory)
            coming = role_marks.add_interview(1, on=(date.today() + timedelta(days=3)).isoformat(), stage="Final", directory=directory)
            held = role_marks.set_held_interviews(1, [{"id": described["id"], "date": day(21), "stage": "Recruiter screen"},
                                                      {"date": day(5), "stage": "Hiring manager"}, {"date": "", "stage": "Other"}],
                                                  company="Beispiel GmbH", directory=directory)
            self.assertEqual(len(held), 3)
            kept = next(item for item in held if item["id"] == described["id"])
            self.assertEqual((kept["date"], kept["note"]), (day(21), "Asked about SQL"))  # notes survive a date change
            ids = [item["id"] for item in role_marks.interviews_for(1, directory=directory)]
            self.assertIn(coming["id"], ids)  # the interview still to come is untouched
            held = role_marks.set_held_interviews(1, [{"id": described["id"], "date": day(21), "stage": "Recruiter screen"}], directory=directory)
            self.assertEqual([item["id"] for item in held], [described["id"]])
            with self.assertRaises(ValueError):
                role_marks.set_held_interviews(1, [{"date": "21.11.2026"}], directory=directory)

    def test_the_cell_shows_count_and_dates(self):
        self.assertEqual(interview_summary([]), "—")
        held = [{"date": "2026-11-12"}, {"date": "2026-12-03"}, {"date": ""}]
        self.assertEqual(interview_summary(held), "3 · 12.11.2026, 03.12.2026 · 1 without date")
        self.assertEqual(interview_summary([{"date": ""}]), "1")

    def test_roles_saved_for_later_are_not_counted_in_the_figures(self):
        jobs = [{"id": 1, "status": "shortlisted"}, {"id": 2, "status": "rejected"}, {"id": 3, "status": "shortlisted"},
                {"id": 4, "status": "discovered", "integrations": {"rxresume": {"state": "failed"}}}]
        figures = overview_figures(jobs, parked={3, 4})
        self.assertEqual(figures, {"positions": 2, "active": 1, "rejected": 1, "saved_for_later": 2, "rx_failed": 0})


if __name__ == "__main__":
    unittest.main()
