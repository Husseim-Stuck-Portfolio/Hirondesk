"""discovery_scan: the Discover search runs without Streamlit, so it can also run without the dashboard."""

from __future__ import annotations

import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))

from application_autopilot import discovery_scan as scan  # noqa: E402


def _arbeitnow(term, **kwargs):
    if term == "Broken":
        raise scan.SourceError("source down")
    return [
        {"slug": "shared", "title": "Data Analyst", "company_name": "Example GmbH", "location": "Berlin", "url": "https://jobs.example.com/shared"},
        {"slug": term, "title": f"{term} role", "company_name": "Sample AG", "location": "Berlin", "url": f"https://jobs.example.com/{term.replace(' ', '-')}"},
    ]


class DiscoveryScanTests(unittest.TestCase):
    def test_the_module_does_not_load_streamlit(self):
        code = "import sys; import application_autopilot.discovery_scan; print('streamlit' in sys.modules)"
        result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env={**os.environ, "PYTHONPATH": str(SRC)}, check=True)
        self.assertEqual(result.stdout.strip(), "False")

    def test_phrases_run_in_order_and_report_each_step(self):
        steps, kept = [], []
        with mock.patch.object(scan, "arbeitnow_search_jobs", _arbeitnow), mock.patch.object(scan, "_record_matches_search", lambda *a, **k: True):
            state = scan.scan_in_order(["Data Analyst", "Broken", "BI Analyst"], "germany", {"Arbeitnow public API"}, [], [],
                                       on_step=lambda done, total, text: steps.append((done, total, text)), on_kept=kept.append)
        self.assertEqual([text.split(" · ")[0] for _, _, text in steps], ["Phrase 1 of 3: Data Analyst", "Phrase 2 of 3: Broken", "Phrase 3 of 3: BI Analyst"])
        self.assertEqual([item["done"] for item in kept], [1, 2, 3])
        self.assertEqual(len(state["results"]), 3)  # the shared posting once, plus one per working phrase
        self.assertEqual(state["failures"], ["Arbeitnow · Broken: source down"])
        self.assertTrue(state["summary"][2].startswith("BI Analyst: 2 found, 1 new"))
        self.assertEqual((state["done"], state["total"]), (3, 3))

    def test_a_progress_bar_from_the_caller_is_used(self):
        events = []

        class Bar:
            def __init__(self, total):
                events.append(("start", total))

            def advance(self, detail=""):
                events.append(("step", detail))

            def finish(self):
                events.append(("end", None))

        with mock.patch.object(scan, "arbeitnow_search_jobs", _arbeitnow), mock.patch.object(scan, "_record_matches_search", lambda *a, **k: True):
            results, failures = scan.scan_sources(["Data Analyst", "BI Analyst"], "germany", {"Arbeitnow public API"}, [], [], progress=Bar)
        self.assertEqual(events, [("start", 2), ("step", "Arbeitnow · Data Analyst"), ("step", "Arbeitnow · BI Analyst"), ("end", None)])
        self.assertEqual((len(results), failures), (3, []))

    def test_count_steps(self):
        self.assertEqual(scan.count_steps(["a", "b"], {"Arbeitnow public API", "Saved company boards"}), 3)
        self.assertEqual(scan.count_steps(["a", "b"], {"Saved company boards"}), 1)


if __name__ == "__main__":
    unittest.main()
