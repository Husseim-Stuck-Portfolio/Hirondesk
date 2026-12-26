"""Review and approve: drafts that did not work can be taken off the list without deleting them."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from application_autopilot import draft_queue  # noqa: E402


def _write(path: Path, text: str = "draft") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class DiscardDraftsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        jobs = self.dir / "claude_workspaces" / "job-7"
        older, newer = jobs / "20261201T100000Z", jobs / "20261220T100000Z"
        for workspace in (older, newer):
            _write(workspace / "drafts" / "Resume_Example.md")
            _write(workspace / "drafts" / "Motivation_letter_Example.md")
        _write(newer / "drafts" / "claims_audit.md")
        self.approved_pdf = _write(newer / "drafts" / "approved" / "Resume_Example.pdf", "pdf")
        _write(self.dir / "claude_workspaces" / "job-8" / "x" / "drafts" / "Lebenslauf_Andere.md")
        _write(self.dir / "claude_workspaces" / "job-8" / "x" / "drafts" / "Anschreiben_Andere.md")

    def tearDown(self):
        self.tmp.cleanup()

    def test_the_role_leaves_review_and_approve(self):
        self.assertEqual(draft_queue.document_state(7, self.dir)["state"], "drafted")
        self.assertEqual(draft_queue.discard_drafts(7, self.dir), 4)
        self.assertEqual(draft_queue.latest_drafts(7, self.dir), {})  # older drafts do not take their place
        self.assertEqual(draft_queue.document_state(7, self.dir)["state"], "none")

    def test_nothing_is_deleted(self):
        draft_queue.discard_drafts(7, self.dir)
        kept = sorted(path.name for path in (self.dir / "claude_workspaces" / "job-7").rglob("discarded/*/*.md"))
        self.assertEqual(kept, ["Motivation_letter_Example.md", "Motivation_letter_Example.md", "Resume_Example.md", "Resume_Example.md"])
        self.assertTrue(self.approved_pdf.is_file())

    def test_other_roles_keep_their_drafts(self):
        draft_queue.discard_drafts(7, self.dir)
        self.assertEqual(draft_queue.document_state(8, self.dir)["state"], "drafted")

    def test_a_role_without_drafts_is_left_alone(self):
        self.assertEqual(draft_queue.discard_drafts(99, self.dir), 0)


if __name__ == "__main__":
    unittest.main()
