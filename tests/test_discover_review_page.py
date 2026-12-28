"""Discover jobs page: 👎 Not appropriate, new roles first, and the record of decisions."""

from __future__ import annotations

import html
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))
SCRIPT = Path(__file__).parent / "fixtures" / "discover_master_app.py"


def card_titles(app) -> list[str]:
    return [html.unescape(re.sub(r"<[^>]+>", "", item.value)) for item in app.markdown if 'class="autopilot-card-title"' in str(item.value)]


def card_buttons(app, label: str) -> list:
    return [button for button in app.button if (button.key or "").startswith("discovery_card_action") and button.label == label]


class DiscoverReviewPageTests(unittest.TestCase):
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

    def _scan(self, app):
        next(button for button in app.button if button.label == "Run Python scan").click().run()
        self.assertFalse(app.exception)

    def test_not_appropriate_moves_below_stays_there_and_can_move_back(self):
        from application_autopilot import discovery_master, discovery_reviews

        app = self._page()
        self._scan(app)
        first_title = card_titles(app)[0]
        card_buttons(app, "👎 Not appropriate")[0].click().run()
        self.assertFalse(app.exception)
        markdown = [item.value for item in app.markdown]
        self.assertIn("#### Not appropriate · 1", markdown)
        self.assertIn("Moved 1 role(s) to Not appropriate, below the list.", [item.value for item in app.success])
        self.assertEqual(card_titles(app)[-2 if "#### Already applied or tracked · 1" in markdown else -1], first_title)
        marked = next(item for item in discovery_master.items() if item["title"] == first_title)
        self.assertEqual(discovery_reviews.decision(discovery_reviews.load(), marked), "not_appropriate")

        # 🧹 Clear list, then the same scan again: every role is new, except the one marked not appropriate
        app.button(key="discovery_master_clear").click().run()
        self._scan(app)
        self.assertIn("#### Not appropriate · 1", [item.value for item in app.markdown])
        caption = next(item.value for item in app.caption if "Last run:" in str(item.value))
        self.assertIn(f"🆕 {len(discovery_master.items()) - 1} new.", caption)

        card_buttons(app, "↩ Move back up")[0].click().run()
        self.assertFalse(app.exception)
        self.assertNotIn("#### Not appropriate · 1", [item.value for item in app.markdown])
        self.assertEqual(discovery_reviews.decision(discovery_reviews.load(), marked), "")

    def test_new_roles_come_first(self):
        app = self._page()
        terms = [box for box in app.checkbox if (box.key or "").startswith("scan_term")]
        later = [box.label for box in terms[3:]]
        for box in terms[3:]:
            box.uncheck()
        app.run()
        self._scan(app)  # the first three phrases
        app.button(key="scan_select_all_terms").click().run()
        self._scan(app)  # all phrases: the roles of the other phrases are new
        titles = card_titles(app)
        new_titles = {f"{term} (m/w/d)" for term in later}
        self.assertEqual(set(titles[:len(new_titles)]), new_titles)

    def test_decisions_on_selected_roles_are_recorded(self):
        from application_autopilot import discovery_reviews

        app = self._page()
        self._scan(app)
        cards = [box for box in app.checkbox if (box.key or "").startswith("discovery_selected_") and not box.disabled]
        cards[0].check()
        cards[1].check()
        app.run()
        app.button(key="scan_not_appropriate").click().run()
        self.assertFalse(app.exception)
        self.assertIn("#### Not appropriate · 2", [item.value for item in app.markdown])
        self.assertFalse([box for box in app.checkbox if (box.key or "").startswith("discovery_selected_") and box.value])
        next(box for box in app.checkbox if (box.key or "").startswith("discovery_selected_") and not box.disabled).check()
        app.run()
        app.button(key="scan_shortlist").click().run()
        decisions = sorted(entry["decision"] for entry in discovery_reviews.load().values())
        self.assertEqual(decisions, ["not_appropriate", "not_appropriate", "shortlisted"])


if __name__ == "__main__":
    unittest.main()
