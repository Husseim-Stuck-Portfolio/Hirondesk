from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from application_autopilot import autopilot_chrome, browser_apply  # noqa: E402


def mac(version: str):
    """Pretend to run on macOS ``version``."""
    return mock.patch.multiple(autopilot_chrome, sys=mock.Mock(platform="darwin"), platform=mock.Mock(mac_ver=lambda: (version, "", "")))


class MacOS13BrowserTests(unittest.TestCase):
    def test_only_macos_13_has_no_bundled_browser(self):
        with mac("13.6.1"):
            self.assertTrue(autopilot_chrome.bundled_browser_unsupported())
        with mac("14.2"):
            self.assertFalse(autopilot_chrome.bundled_browser_unsupported())

    def test_status_on_macos_13_without_chrome_says_what_to_do(self):
        with mac("13.6.1"), mock.patch.object(browser_apply, "playwright_available", return_value=True), \
                mock.patch.object(autopilot_chrome, "chrome_executable", return_value=None), \
                mock.patch("playwright.sync_api.sync_playwright", side_effect=RuntimeError("no chromium on mac13")):
            status = browser_apply.browser_support_status()
        self.assertFalse(status["available"])
        self.assertIn("macOS 13", status["label"])
        self.assertIn("Google Chrome", status["detail"])

    def test_status_on_macos_13_with_chrome_is_ready(self):
        with mac("13.6.1"), mock.patch.object(browser_apply, "playwright_available", return_value=True), \
                mock.patch.object(autopilot_chrome, "chrome_executable", return_value="/Applications/Google Chrome.app"):
            self.assertTrue(browser_apply.browser_support_status()["available"])

    def test_missing_chrome_on_macos_13_does_not_offer_the_test_browser(self):
        with tempfile.TemporaryDirectory() as directory, mac("13.6.1"), \
                mock.patch.object(autopilot_chrome, "running_endpoint", return_value=""), \
                mock.patch.object(autopilot_chrome, "chrome_executable", return_value=None):
            with self.assertRaises(autopilot_chrome.AutopilotChromeError) as caught:
                autopilot_chrome.ensure_running(directory)
        self.assertIn("macOS 13", str(caught.exception))
        self.assertNotIn("test browser", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
