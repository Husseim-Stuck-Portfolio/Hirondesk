"""Draft queue: failed, cancelled and paused roles can be removed from the queue."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from application_autopilot import draft_queue  # noqa: E402


def _entry(job_id: int) -> dict:
    return {"job_id": job_id, "title": f"Role {job_id}", "company": "Example GmbH", "workspace": f"workspace-{job_id}",
            "language": "English", "angle": "analyst", "resume_name": "Resume_Role", "letter_name": "Motivation_letter_Role"}


class RemoveFailedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        added = draft_queue.enqueue([_entry(n) for n in range(1, 6)], self.dir)
        self.ids = [item["id"] for item in added]
        for item_id, status in zip(self.ids, ["failed", "failed", "cancelled", "queued", "drafted"]):
            draft_queue.update_item(item_id, self.dir, status=status)

    def tearDown(self):
        self.tmp.cleanup()

    def _statuses(self) -> dict[str, str]:
        return {item["id"]: item["status"] for item in draft_queue.load_queue(self.dir)["items"]}

    def test_one_failed_role_can_be_removed(self):
        draft_queue.remove_item(self.ids[0], self.dir)
        self.assertNotIn(self.ids[0], self._statuses())
        self.assertEqual(len(self._statuses()), 4)

    def test_a_waiting_or_drafted_role_is_not_removed_this_way(self):
        draft_queue.remove_item(self.ids[3], self.dir)
        draft_queue.remove_item(self.ids[4], self.dir)
        self.assertEqual(self._statuses()[self.ids[3]], "queued")
        self.assertEqual(self._statuses()[self.ids[4]], "drafted")

    def test_remove_failed_takes_every_failed_role_and_nothing_else(self):
        self.assertEqual(draft_queue.remove_failed(self.dir), 2)
        self.assertEqual(sorted(self._statuses().values()), ["cancelled", "drafted", "queued"])

    def test_the_role_shows_no_documents_once_its_failed_draft_is_removed(self):
        self.assertEqual(draft_queue.document_state(1, self.dir)["state"], "failed")
        draft_queue.remove_item(self.ids[0], self.dir)
        self.assertEqual(draft_queue.document_state(1, self.dir)["state"], "none")


if __name__ == "__main__":
    unittest.main()
