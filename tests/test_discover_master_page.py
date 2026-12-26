"""Discover jobs page: queue searches, run the queue, and work through the master list."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))
SCRIPT = Path(__file__).parent / "fixtures" / "discover_master_app.py"


class DiscoverMasterPageTests(unittest.TestCase):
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
        app.session_state["discovery_work_mode"] = "remote_anywhere"
        app.run()
        families = app.multiselect(key="discovery_role_families")
        families.set_value(families.options[:1]).run()
        app.button(key="scan_select_all_terms").click().run()
        return app

    def test_queued_searches_run_into_one_master_list(self):
        from application_autopilot import discovery_master

        app = self._page()
        app.button(key="discovery_queue_add").click().run()
        terms = [box for box in app.checkbox if (box.key or "").startswith("scan_term")]
        for box in terms[3:]:
            box.uncheck()
        app.run()
        app.button(key="discovery_queue_add").click().run()
        queue = discovery_master.load_queue()
        self.assertEqual(len(queue), 2)
        self.assertEqual([button.label for button in app.button if button.key == "discovery_queue_run"], ["▶ Run queue · 2 search(es)"])
        app.button(key="discovery_queue_run").click().run()
        self.assertFalse(app.exception)
        roles = discovery_master.items()
        found = len(queue[0]["terms"]) + 1  # one role per phrase of the bigger search, plus the posting every phrase finds
        self.assertEqual(len(roles), found)
        self.assertIn(f"### Master list · {found} unique job posting(s)", [item.value for item in app.markdown])
        shared = next(item for item in roles if item["discovery"]["key"].endswith("/shared"))
        self.assertEqual(len(shared["discovery"]["searches"]), 2)
        self.assertIn("#### Already applied or tracked · 1", [item.value for item in app.markdown])  # the fictional tracked role

    def test_roles_you_act_on_move_below_and_are_unticked(self):
        from application_autopilot import discovery_master

        app = self._page()
        next(button for button in app.button if button.label == "Run Python scan").click().run()
        cards = [box for box in app.checkbox if (box.key or "").startswith("discovery_selected_") and not box.disabled]
        cards[0].check()
        cards[1].check()
        app.run()
        app.button(key="scan_shortlist").click().run()
        self.assertFalse(app.exception)
        self.assertIn("#### Already applied or tracked · 3", [item.value for item in app.markdown])
        self.assertFalse([box for box in app.checkbox if (box.key or "").startswith("discovery_selected_") and box.value])
        before = len(discovery_master.items())
        next(box for box in app.checkbox if (box.key or "").startswith("discovery_selected_") and not box.disabled).check()
        app.run()
        app.button(key="scan_save_for_later").click().run()
        self.assertEqual(len(discovery_master.items()), before - 1)


if __name__ == "__main__":
    unittest.main()
