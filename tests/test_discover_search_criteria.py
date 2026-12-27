"""Discover jobs: the job families and your own search phrases are on the page, not hidden in a closed box."""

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
SCRIPT = Path(__file__).parent / "fixtures" / "discover_master_app.py"


class SearchCriteriaTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.env = mock.patch.dict(os.environ, {"APPLICATION_AUTOPILOT_DATA_DIR": self.tmp.name, "HIRONDESK_SRC": str(SRC)})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def _page(self):
        from streamlit.testing.v1 import AppTest

        app = AppTest.from_file(str(SCRIPT), default_timeout=120)
        app.run()
        self.assertFalse(app.exception)
        return app

    def test_the_job_family_picker_is_not_inside_a_closed_box(self):
        app = self._page()
        self.assertTrue(app.multiselect(key="discovery_role_families"))
        inside_boxes = [box.label for box in app.expander if any(item.key == "discovery_role_families" for item in box.multiselect)]
        self.assertEqual(inside_boxes, [])

    def test_your_own_search_phrase_can_be_typed_on_the_page_and_is_ticked(self):
        app = self._page()
        field = app.text_input(key="discovery_add_phrase")
        self.assertEqual([box.label for box in app.expander if any(item.key == "discovery_add_phrase" for item in box.text_input)], [])
        field.input("Fictional Data Steward")  # typed and submitted together, as in a browser form
        app.button(key="discovery_add_phrase_button").click().run()
        self.assertFalse(app.exception)
        settings = json.loads((Path(self.tmp.name) / "dashboard_settings.json").read_text(encoding="utf-8"))
        self.assertIn("Fictional Data Steward", settings["custom_keywords"])
        ticked = [box.label for box in app.checkbox if (box.key or "").startswith("scan_term") and box.value]
        self.assertIn("Fictional Data Steward", ticked)

    def test_a_phrase_already_in_the_list_is_not_added_twice(self):
        app = self._page()
        app.text_input(key="discovery_add_phrase").input("Fictional Data Steward")
        app.button(key="discovery_add_phrase_button").click().run()
        app.text_input(key="discovery_add_phrase").input("FICTIONAL DATA STEWARD")
        app.button(key="discovery_add_phrase_button").click().run()
        self.assertTrue([item for item in app.warning if "already" in item.value])
        settings = json.loads((Path(self.tmp.name) / "dashboard_settings.json").read_text(encoding="utf-8"))
        self.assertEqual(settings["custom_keywords"], ["Fictional Data Steward"])


if __name__ == "__main__":
    unittest.main()
