"""Discover jobs: search the phrases one after another and merge what each one finds."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

SCRIPT = Path(__file__).parent / "fixtures" / "discover_phrase_queue_app.py"


def _run(stop_at: str = ""):
    from streamlit.testing.v1 import AppTest

    with mock.patch.dict(os.environ, {"HIRONDESK_SRC": str(Path(__file__).resolve().parents[1] / "src"), "STOP_AT": stop_at}):
        app = AppTest.from_file(str(SCRIPT), default_timeout=60)
        app.run()
    return app


class MergeTests(unittest.TestCase):
    def test_a_posting_found_by_two_phrases_is_listed_once_with_both(self):
        from application_autopilot.views.discover import _merge_scan_results

        def record(term):
            return {"source": "arbeitnow", "source_key": "shared", "title": "Data Analyst", "company_name": "Example GmbH",
                    "url": "https://jobs.example.com/shared", "matched_search_terms": [term], "source_names": ["arbeitnow"],
                    "autopilot_sources": [{"source": "arbeitnow", "source_key": "shared", "source_payload": {}}]}

        merged: dict = {}
        self.assertEqual(_merge_scan_results(merged, [record("Data Analyst")]), 1)
        self.assertEqual(_merge_scan_results(merged, [record("BI Analyst")]), 0)
        self.assertEqual(len(merged), 1)
        only = next(iter(merged.values()))
        self.assertEqual(only["matched_search_terms"], ["Data Analyst", "BI Analyst"])
        self.assertEqual(len(only["autopilot_sources"]), 1)


class PhraseQueueTests(unittest.TestCase):
    def test_phrases_run_in_order_and_duplicates_are_merged(self):
        app = _run()
        self.assertFalse(app.exception)
        calls = app.session_state["calls"]
        self.assertEqual([term for source, term in calls if source == "arbeitnow"], [f"Phrase {n}" for n in range(1, 8)])
        # HiringCafe keeps its limit of 5 phrases per scan; company boards are read once, at the end.
        self.assertEqual([term for source, term in calls if source == "hiringcafe"], [f"Phrase {n}" for n in range(1, 6)])
        self.assertEqual([source for source, _ in calls].count("board"), 1)
        self.assertEqual(calls[-1][0], "board")
        results = app.session_state["results"]
        self.assertEqual(len(results), 1 + 7 + 1)  # the shared posting once, one per phrase, one from the board
        shared = next(item for item in results if item["url"].endswith("/shared"))
        self.assertEqual(len(shared["matched_search_terms"]), 7)
        summary = app.session_state["python_scan_summary"]
        self.assertTrue(summary[0].startswith("Phrase 1: 2 found, 2 new"))
        self.assertTrue(summary[1].startswith("Phrase 2: 2 found, 1 new, 1 already found"))
        self.assertEqual(app.session_state["python_scan_progress"], {"done": 8, "total": 8})
        self.assertTrue(any("HiringCafe searched the first 5 phrases" in item for item in app.session_state["python_scan_failures"]))

    def test_roles_found_before_a_stop_are_kept(self):
        app = _run(stop_at="Phrase 3")
        self.assertTrue(app.exception)  # the run ended during phrase 3
        self.assertEqual(app.session_state["python_scan_progress"], {"done": 2, "total": 8})
        self.assertEqual(len(app.session_state["python_scan_results"]), 3)


if __name__ == "__main__":
    unittest.main()
