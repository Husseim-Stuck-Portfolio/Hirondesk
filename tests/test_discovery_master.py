"""Discover jobs: the search queue and the master list (no dashboard needed)."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from application_autopilot import discovery_master as master, discovery_scan as scan  # noqa: E402

BERLIN = {"id": "de-berlin", "name": "Berlin", "country": "DE"}


def _search(terms, **extra):
    return {"terms": terms, "region": "local", "sources": {"Arbeitnow public API"}, "location_filter": "Berlin", "selected_places": [BERLIN], **extra}


def _record(slug, title="Data Analyst", term="Data Analyst"):
    return {"source": "arbeitnow", "source_key": slug, "slug": slug, "title": title, "company_name": "Example GmbH", "location": "Berlin",
            "url": f"https://jobs.example.com/{slug}", "matched_search_terms": [term], "source_names": ["arbeitnow"],
            "autopilot_sources": [{"source": "arbeitnow", "source_key": slug, "source_payload": {}}]}


def _arbeitnow(term, **kwargs):
    if term == "Broken":
        raise scan.SourceError("source down")
    return [{"slug": "shared", "title": "Data Analyst", "company_name": "Example GmbH", "location": "Berlin", "url": "https://jobs.example.com/shared"},
            {"slug": term.replace(" ", "-"), "title": f"{term} role", "company_name": "Sample AG", "location": "Berlin",
             "url": f"https://jobs.example.com/{term.replace(' ', '-')}"}]


class QueueTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_searches_keep_their_settings_and_order(self):
        first = master.add_search(_search(["Data Analyst", "BI Analyst", "SQL"]), self.dir)
        second = master.add_search(_search(["Python"], region="worldwide_remote", location_filter=""), self.dir)
        self.assertEqual(first["name"], "Data Analyst, BI Analyst +1 · Berlin")
        self.assertEqual(second["name"], "Python · remote, anywhere")
        self.assertEqual([item["id"] for item in master.load_queue(self.dir)], [first["id"], second["id"]])
        self.assertEqual(master.load_queue(self.dir)[0]["selected_places"], [BERLIN])
        master.move_search(second["id"], -1, self.dir)
        master.rename_search(first["id"], "Analyst roles in Berlin", self.dir)
        self.assertEqual([item["name"] for item in master.load_queue(self.dir)], ["Python · remote, anywhere", "Analyst roles in Berlin"])
        master.remove_search(second["id"], self.dir)
        self.assertEqual(len(master.load_queue(self.dir)), 1)

    def test_a_search_needs_phrases_and_sources(self):
        with self.assertRaises(ValueError):
            master.add_search(_search([]), self.dir)
        with self.assertRaises(ValueError):
            master.add_search(_search(["Data Analyst"], sources=set()), self.dir)


class MasterListTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_duplicates_are_merged_and_each_role_remembers_its_searches(self):
        run = master.start_run("test", self.dir)
        self.assertEqual(master.add_results([_record("a"), _record("b")], run_id=run, search_name="One", query="q", region="local", directory=self.dir), 2)
        self.assertEqual(master.add_results([_record("a", term="BI Analyst")], run_id=run, search_name="Two", query="q", region="local", directory=self.dir), 0)
        roles = {item["discovery"]["key"]: item for item in master.items(self.dir)}
        self.assertEqual(len(roles), 2)
        shared = roles["https://jobs.example.com/a"]
        self.assertEqual(shared["discovery"]["searches"], ["One", "Two"])
        self.assertEqual(shared["matched_search_terms"], ["Data Analyst", "BI Analyst"])

    def test_new_means_first_found_in_the_latest_run(self):
        first = master.start_run("first", self.dir)
        master.add_results([_record("a")], run_id=first, search_name="One", query="q", region="local", directory=self.dir)
        second = master.start_run("second", self.dir)
        master.add_results([_record("a"), _record("b")], run_id=second, search_name="One", query="q", region="local", directory=self.dir)
        run = master.last_run(self.dir)
        self.assertEqual((run["id"], run["new"]), (second, 1))
        self.assertEqual({item["discovery"]["key"]: master.is_new(item, run) for item in master.items(self.dir)},
                         {"https://jobs.example.com/a": False, "https://jobs.example.com/b": True})

    def test_roles_can_be_removed_and_the_list_cleared(self):
        run = master.start_run("test", self.dir)
        master.add_results([_record("a"), _record("b")], run_id=run, search_name="One", query="q", region="local", directory=self.dir)
        self.assertEqual(master.remove(["https://jobs.example.com/a"], self.dir), 1)
        self.assertEqual(len(master.items(self.dir)), 1)
        master.clear(self.dir)
        self.assertEqual(master.items(self.dir), [])
        self.assertEqual(master.last_run(self.dir)["id"], run)  # the run history stays


class RunQueueTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        master.add_search(_search(["Data Analyst", "Broken"], name="Analyst"), self.dir)
        master.add_search(_search(["BI Analyst"], name="BI"), self.dir)
        self.patches = [mock.patch.object(scan, "arbeitnow_search_jobs", _arbeitnow), mock.patch.object(scan, "_record_matches_search", lambda *a, **k: True)]
        for patch in self.patches:
            patch.start()

    def tearDown(self):
        for patch in self.patches:
            patch.stop()
        self.tmp.cleanup()

    def test_the_queue_runs_in_order_into_one_master_list(self):
        seen = []
        outcome = master.run_queue(self.dir, on_search=lambda index, count, search: seen.append((index, count, search["name"])))
        self.assertEqual(seen, [(0, 2, "Analyst"), (1, 2, "BI")])
        self.assertEqual((outcome["searches"], outcome["found"], outcome["new"]), (2, 3, 3))
        self.assertEqual(outcome["failures"], ["Analyst: Arbeitnow · Broken: source down"])
        self.assertEqual(outcome["summary"][0], "Analyst · Data Analyst: 2 found, 2 new, 0 already found by an earlier phrase")
        shared = next(item for item in master.items(self.dir) if item["discovery"]["key"].endswith("/shared"))
        self.assertEqual(shared["discovery"]["searches"], ["Analyst", "BI"])
        run = master.last_run(self.dir)
        self.assertTrue(run["complete"])
        self.assertEqual((run["found"], run["new"]), (3, 3))

    def test_a_run_that_stops_keeps_what_it_found(self):
        def stop(state):
            raise KeyboardInterrupt  # the dashboard stops a run the same way: in the middle of it

        with self.assertRaises(KeyboardInterrupt):
            master.run_queue(self.dir, on_kept=stop)
        self.assertEqual(len(master.items(self.dir)), 2)  # the first phrase's roles
        self.assertFalse(master.last_run(self.dir)["complete"])


if __name__ == "__main__":
    unittest.main()
