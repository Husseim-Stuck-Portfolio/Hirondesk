"""Discover jobs: search each place and each phrase once, within the sources' limits."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))

from application_autopilot import discovery_master, discovery_scan as scan  # noqa: E402

ZURICH = {"id": "city:1", "name": "Zurich", "kind": "city", "country": "CH"}
BASEL = {"id": "city:2", "name": "Basel", "kind": "city", "country": "CH"}
GERMANY = {"id": "country:DE", "name": "Germany", "kind": "country", "country": "DE"}


class Sources:
    """Fake job sources that record every request, in order."""

    def __init__(self, events: list[str] | None = None):
        self.calls: list[tuple[str, str, str]] = []
        self.events = events if events is not None else []

    def _record(self, call):
        self.calls.append(call)
        self.events.append(call[0])

    def arbeitnow(self, term, region="", limit=25, location=""):
        self._record(("arbeitnow", term, location))
        if term == "Broken":
            raise scan.SourceError("source down")
        return [{"slug": "shared", "title": "Data Analyst", "company_name": "Example GmbH", "location": "Zurich", "url": "https://jobs.example.com/shared"},
                {"slug": f"{term}-{location}".replace(" ", "-"), "title": f"{term} role", "company_name": "Sample AG", "location": location or "Remote",
                 "url": f"https://jobs.example.com/{term}-{location}".replace(" ", "-")}]

    def hiringcafe(self, term, limit=20, region="", location=""):
        self._record(("hiringcafe", term, location))
        return []

    def englishjobs(self, term, region="", limit=30):
        self._record(("englishjobs", term, ""))
        return []


class ScanEachTests(unittest.TestCase):
    def setUp(self):
        self.sources = Sources()
        self.patches = [mock.patch.object(scan, "arbeitnow_search_jobs", self.sources.arbeitnow),
                        mock.patch.object(scan, "hiringcafe_search_jobs", self.sources.hiringcafe),
                        mock.patch.object(scan, "englishjobs_search_jobs", self.sources.englishjobs),
                        mock.patch.object(scan, "_record_matches_search", lambda *a, **k: True)]
        for patch in self.patches:
            patch.start()

    def tearDown(self):
        for patch in self.patches:
            patch.stop()

    def test_each_place_is_one_pass_and_remote_countries_one_more(self):
        passes = scan.scan_passes("local", [ZURICH, BASEL], {"city:1": 30, "city:2": 10}, [GERMANY])
        self.assertEqual([item["label"] for item in passes], [scan.display_place(ZURICH), scan.display_place(BASEL), "Remote in " + scan.display_place(GERMANY)])
        self.assertEqual(passes[0]["radius_by_id"], {"city:1": 30})
        self.assertEqual(passes[2]["selected_places"], [])
        self.assertEqual([item["label"] for item in scan.scan_passes("worldwide_remote")], ["Remote, anywhere"])

    def test_every_place_and_phrase_is_searched_once_and_its_return_shown(self):
        state = scan.scan_each(["Data Analyst", "Broken", "BI Analyst"], "local", {"Arbeitnow public API"}, [], [],
                               selected_places=[ZURICH, BASEL], wait=lambda seconds, on_wait=None: None)
        self.assertEqual([(term, location) for _, term, location in self.sources.calls],
                         [(term, place) for place in ("Zurich", "Basel") for term in ("Data Analyst", "Broken", "BI Analyst")])
        zurich, basel = scan.display_place(ZURICH), scan.display_place(BASEL)
        self.assertEqual([(item["place"], item["phrase"], item["found"], item["new"]) for item in state["combinations"]],
                         [(zurich, "Data Analyst", 2, 2), (zurich, "Broken", 0, 0), (zurich, "BI Analyst", 2, 1),
                          (basel, "Data Analyst", 2, 1), (basel, "Broken", 0, 0), (basel, "BI Analyst", 2, 1)])
        self.assertEqual(len(state["results"]), 5)  # the shared posting once, plus one per working place and phrase
        self.assertEqual(state["failures"], [f"{zurich}: Arbeitnow · Broken: source down", f"{basel}: Arbeitnow · Broken: source down"])
        self.assertEqual((state["done"], state["total"]), (6, 6))

    def test_limited_sources_get_blocks_with_a_pause_and_every_phrase_is_covered(self):
        waits: list[int] = []
        terms = [f"Phrase {n}" for n in range(1, 14)]
        sources = {"Arbeitnow public API", "HiringCafe read-only search", "EnglishJobs.de public search"}
        events = self.sources.events

        def wait(seconds, on_wait=None):
            waits.append(seconds)
            events.append("wait")

        scan.scan_each(terms, "worldwide_remote", sources, [], [], wait=wait)
        for source, limit in (("hiringcafe", 5), ("englishjobs", 12)):
            self.assertEqual([term for name, term, _ in self.sources.calls if name == source], terms)  # every phrase covered
            in_a_row = 0
            for event in events:
                in_a_row = 0 if event == "wait" else in_a_row + (event == source)
                self.assertLessEqual(in_a_row, limit, f"{source} got more than {limit} searches in a row")
        self.assertTrue(waits)
        self.assertEqual(set(waits), {scan.BLOCK_PAUSE_SECONDS})
        self.assertEqual(scan.BLOCK_PAUSE_SECONDS, 60)

    def test_the_pause_counts_down_a_second_at_a_time(self):
        seen = []
        with mock.patch.object(scan.time, "sleep", lambda seconds: None):
            scan._wait(3, seen.append)
        self.assertEqual(seen, [3, 2, 1])


class QueueEachTests(unittest.TestCase):
    def test_a_queued_search_can_search_each_place_and_phrase(self):
        sources = Sources()
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(scan, "arbeitnow_search_jobs", sources.arbeitnow), mock.patch.object(scan, "_record_matches_search", lambda *a, **k: True):
            entry = discovery_master.add_search({"terms": ["Data Analyst", "BI Analyst"], "region": "local", "sources": {"Arbeitnow public API"},
                                                 "location_filter": "Zurich; Basel", "selected_places": [ZURICH, BASEL], "mode": "each", "name": "Swiss"}, folder)
            self.assertTrue(discovery_master.describe(entry).endswith("each place and phrase separately"))
            outcome = discovery_master.run_queue(folder)
        self.assertEqual(len(outcome["combinations"]), 4)
        self.assertEqual({item["search"] for item in outcome["combinations"]}, {"Swiss"})
        self.assertEqual([location for _, _, location in sources.calls], ["Zurich", "Zurich", "Basel", "Basel"])


class PageTests(unittest.TestCase):
    def test_choosing_each_place_and_phrase_shows_what_every_combination_returned(self):
        from streamlit.testing.v1 import AppTest

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder, \
                mock.patch.dict(os.environ, {"APPLICATION_AUTOPILOT_DATA_DIR": folder, "HIRONDESK_SRC": str(SRC)}):
            app = AppTest.from_file(str(Path(__file__).parent / "fixtures" / "discover_master_app.py"), default_timeout=120)
            app.session_state["discovery_work_mode"] = "remote_anywhere"
            app.run()
            families = app.multiselect(key="discovery_role_families")
            families.set_value(families.options[:1]).run()
            app.button(key="scan_select_all_terms").click().run()
            app.radio(key="discovery_scan_mode").set_value("each").run()
            phrases = len([box for box in app.checkbox if (box.key or "").startswith("scan_term") and box.value])
            self.assertTrue([item for item in app.caption if f"each of {phrases} phrase(s) on its own: {phrases} search(es)" in item.value])
            next(button for button in app.button if button.label == "Run Python scan").click().run()
            self.assertFalse(app.exception)
            self.assertIn(f"**What each place and phrase returned** · {phrases} of {phrases} combination(s) found roles", [item.value for item in app.markdown])
            self.assertEqual(len(discovery_master.items()), phrases + 1)
            app.button(key="discovery_queue_add").click().run()
            self.assertEqual(discovery_master.load_queue()[0]["mode"], "each")


if __name__ == "__main__":
    unittest.main()
