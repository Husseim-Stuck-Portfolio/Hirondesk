"""The record of roles reviewed in Discover jobs: decisions, moving back up, and keeping them across scans."""

from __future__ import annotations

import json
import sys
from datetime import datetime
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from application_autopilot import discovery_master, discovery_reviews  # noqa: E402

ROLE = {"title": "Data Analyst (m/w/d)", "company": "Beispiel GmbH", "location": "Musterstadt", "url": "https://jobs.example.com/data-analyst",
        "source": "arbeitnow", "source_names": ["Arbeitnow public API"]}
OTHER = {"title": "BI Analyst", "company": "Sample AG", "location": "Musterdorf", "url": "https://jobs.example.com/bi-analyst", "source": "arbeitnow"}


class DiscoveryReviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _listed(self):
        run = discovery_master.start_run("Search", self.dir)
        discovery_master.add_results([dict(ROLE), dict(OTHER)], run_id=run, search_name="Search", query="Data Analyst", region="country", directory=self.dir)
        return {item["title"]: item for item in discovery_master.items(self.dir)}

    def test_a_decision_is_kept_with_the_role_and_its_date(self):
        roles = self._listed()
        self.assertEqual(discovery_reviews.record([roles["Data Analyst (m/w/d)"]], "not_appropriate", self.dir), 1)
        entries = discovery_reviews.load(self.dir)
        self.assertEqual(discovery_reviews.decision(entries, roles["Data Analyst (m/w/d)"]), "not_appropriate")
        self.assertEqual(discovery_reviews.decision(entries, roles["BI Analyst"]), "")
        entry = entries[roles["Data Analyst (m/w/d)"]["discovery"]["key"]]
        self.assertEqual((entry["title"], entry["company"], entry["location"], entry["source"]),
                         ("Data Analyst (m/w/d)", "Beispiel GmbH", "Musterstadt", "Arbeitnow public API"))
        self.assertRegex(entry["decided_at"], r"^\d{4}-\d{2}-\d{2}T")
        # the newest decision counts, and the history keeps both
        discovery_reviews.record([roles["Data Analyst (m/w/d)"]], "shortlisted", self.dir)
        entry = discovery_reviews.load(self.dir)[roles["Data Analyst (m/w/d)"]["discovery"]["key"]]
        self.assertEqual(entry["decision"], "shortlisted")
        self.assertEqual([step["decision"] for step in entry["history"]], ["not_appropriate", "shortlisted"])

    def test_move_back_up_only_undoes_not_appropriate(self):
        roles = self._listed()
        key = roles["Data Analyst (m/w/d)"]["discovery"]["key"]
        discovery_reviews.record([roles["Data Analyst (m/w/d)"]], "not_appropriate", self.dir)
        self.assertTrue(discovery_reviews.move_back(key, self.dir))
        entry = discovery_reviews.load(self.dir)[key]
        self.assertEqual(entry["decision"], "")
        self.assertEqual([step["decision"] for step in entry["history"]], ["not_appropriate", "moved_back"])
        self.assertFalse(discovery_reviews.move_back(key, self.dir))  # nothing left to undo
        discovery_reviews.record([roles["BI Analyst"]], "pipeline", self.dir)
        self.assertFalse(discovery_reviews.move_back(roles["BI Analyst"]["discovery"]["key"], self.dir))

    def test_the_decision_outlives_clear_list_and_a_new_scan(self):
        roles = self._listed()
        discovery_reviews.record([roles["Data Analyst (m/w/d)"]], "not_appropriate", self.dir)
        discovery_master.clear(self.dir)
        found_again = self._listed()["Data Analyst (m/w/d)"]
        self.assertEqual(discovery_reviews.decision(discovery_reviews.load(self.dir), found_again), "not_appropriate")
        # a role that never was on the list gets the same key from its posting address
        self.assertEqual(discovery_reviews.key_of(dict(ROLE)), found_again["discovery"]["key"])

    def test_reviewed_lists_current_decisions_oldest_first(self):
        roles = self._listed()
        discovery_reviews.record([roles["BI Analyst"]], "saved_for_later", self.dir)
        discovery_reviews.record([roles["Data Analyst (m/w/d)"]], "not_appropriate", self.dir)
        discovery_reviews.move_back(roles["Data Analyst (m/w/d)"]["discovery"]["key"], self.dir)
        rows = discovery_reviews.reviewed(discovery_reviews.load(self.dir))
        self.assertEqual([(row["title"], row["decision"]) for row in rows], [("BI Analyst", "saved_for_later")])

    def test_the_decision_day_is_the_local_day(self):
        stamp = "2026-12-27T23:30:00+00:00"  # half past midnight in Berlin
        expected = datetime.fromisoformat(stamp).astimezone().date().isoformat()
        self.assertEqual(discovery_reviews.decided_on({"decided_at": stamp}), expected)
        self.assertEqual(discovery_reviews.decided_on({"decided_at": "unknown"}), "")
        self.assertEqual(discovery_reviews.decided_on({}), "")

    def test_unknown_decisions_are_refused_and_the_file_stays_private_json(self):
        roles = self._listed()
        with self.assertRaises(ValueError):
            discovery_reviews.record([roles["BI Analyst"]], "maybe", self.dir)
        discovery_reviews.record([roles["BI Analyst"]], "pipeline", self.dir)
        saved = json.loads((self.dir / discovery_reviews.REVIEWS_FILE).read_text(encoding="utf-8"))
        self.assertEqual(list(saved), [roles["BI Analyst"]["discovery"]["key"]])


if __name__ == "__main__":
    unittest.main()
