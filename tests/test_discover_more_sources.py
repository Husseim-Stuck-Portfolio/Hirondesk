"""Discover jobs page: the More public sources section."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))
sys.path.insert(0, str(Path(__file__).parent))
SCRIPT = Path(__file__).parent / "fixtures" / "discover_master_app.py"

from test_public_job_apis import FakeRequests  # noqa: E402


class DiscoverMoreSourcesPageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.env = mock.patch.dict(os.environ, {"APPLICATION_AUTOPILOT_DATA_DIR": self.tmp.name, "HIRONDESK_SRC": str(SRC)})
        self.env.start()
        from application_autopilot import public_job_apis

        public_job_apis._LIST_CACHE.clear()
        self.requests = FakeRequests()
        self.fake = mock.patch.object(public_job_apis, "_request_json", self.requests)
        self.fake.start()

    def tearDown(self):
        self.fake.stop()
        self.env.stop()
        self.tmp.cleanup()

    def _page(self):
        from streamlit.testing.v1 import AppTest

        app = AppTest.from_file(str(SCRIPT), default_timeout=120)
        app.session_state["discovery_work_mode"] = "remote_anywhere"
        app.run()
        families = app.multiselect(key="discovery_role_families")
        families.set_value(families.options[:1]).run()
        app.button(key="scan_select_all_terms").click().run()
        return app

    def test_ticked_source_is_saved_and_searched(self):
        from application_autopilot import discovery_master

        app = self._page()
        self.assertIn("More public sources: Germany, Switzerland, Europe and remote · 0 of 12 ticked", [item.label for item in app.expander])
        self.assertEqual([box.label for box in app.checkbox if (box.key or "") in {"scan_source_bundesagentur", "scan_source_swissdevjobs"}],
                         ["Bundesagentur für Arbeit", "SwissDevJobs"])
        app.checkbox(key="scan_source_arbeitnow").uncheck().run()
        app.checkbox(key="scan_source_swissdevjobs").check().run()
        self.assertFalse(app.exception)
        self.assertIn("More public sources: Germany, Switzerland, Europe and remote · 1 of 12 ticked", [item.label for item in app.expander])
        settings = json.loads((Path(self.tmp.name) / "dashboard_settings.json").read_text(encoding="utf-8"))
        self.assertIn("scan_source_swissdevjobs", settings["selected_search_sources"])
        self.assertNotIn("scan_source_arbeitnow", settings["selected_search_sources"])

        next(button for button in app.button if button.label == "Run Python scan").click().run()
        self.assertFalse(app.exception)
        self.assertEqual([call["host"] for call in self.requests.calls], ["swissdevjobs.ch"])  # one download for all phrases
        found = {item["title"] for item in discovery_master.items()}
        self.assertEqual(found, {"Data Engineer", "Data Analyst"})


if __name__ == "__main__":
    unittest.main()
