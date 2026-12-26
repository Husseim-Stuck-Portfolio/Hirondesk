"""Apply now must not give up on the first slow answer from Chrome or Reactive Resume."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from application_autopilot import autopilot_chrome  # noqa: E402
from application_autopilot.browser_apply import ApplicationBrowserSession, BrowserApplyError  # noqa: E402

JOB = {"id": 1, "url": "https://jobs.example.com/1"}


class _Page:
    url = "https://jobs.example.com/1"

    def goto(self, *args, **kwargs):
        return None

    def bring_to_front(self):
        return None

    def is_closed(self):
        return False


class _Context:
    def __init__(self):
        self.pages: list[_Page] = []

    def new_page(self):
        page = _Page()
        self.pages.append(page)
        return page


class _Runtime:
    """Stands in for Playwright: connect_over_cdp answers from a list of outcomes."""

    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.timeouts: list[int] = []
        self.chromium = SimpleNamespace(connect_over_cdp=self._connect)

    def _connect(self, endpoint, timeout=None):
        self.timeouts.append(timeout)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    def stop(self):
        return None


class ChromeConnectTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = Path(self.tmp.name)
        self.env = mock.patch.dict(os.environ, {"APPLICATION_AUTOPILOT_DATA_DIR": self.tmp.name})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def _open(self, runtime):
        with mock.patch.object(autopilot_chrome, "browser_mode", return_value="chrome"), \
                mock.patch.object(autopilot_chrome, "ensure_running", return_value="http://127.0.0.1:9") as ensure, \
                mock.patch("playwright.sync_api.sync_playwright", return_value=SimpleNamespace(start=lambda: runtime)):
            session = ApplicationBrowserSession(JOB, self.dir)
            try:
                session.__enter__()
            finally:
                session.close()
        return ensure

    def test_a_slow_chrome_gets_a_second_longer_try(self):
        from playwright.sync_api import Error as PlaywrightError

        runtime = _Runtime([PlaywrightError("Timeout 20000ms exceeded."), SimpleNamespace(contexts=[_Context()])])
        ensure = self._open(runtime)
        self.assertEqual(len(runtime.timeouts), 2)
        self.assertGreater(runtime.timeouts[1], runtime.timeouts[0])
        self.assertEqual(ensure.call_count, 2)  # Chrome is checked (and started if it closed) before the second try

    def test_the_reason_is_shown_when_both_tries_fail(self):
        from playwright.sync_api import Error as PlaywrightError

        runtime = _Runtime([PlaywrightError("Timeout 20000ms exceeded."), PlaywrightError("Timeout 60000ms exceeded.")])
        with self.assertRaises(BrowserApplyError) as caught:
            self._open(runtime)
        message = str(caught.exception)
        self.assertIn("Timeout 60000ms exceeded.", message)
        self.assertIn("Press Apply again", message)


class _Response:
    def __init__(self, body: bytes):
        self.body = body

    def read(self, size=-1):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class ReactiveResumeReadTests(unittest.TestCase):
    def test_a_slow_read_is_tried_again_with_a_longer_wait(self):
        from application_autopilot import rxresume

        calls: list[float] = []

        def opener(request, timeout=None):
            calls.append(timeout)
            if len(calls) == 1:
                raise TimeoutError("timed out")
            return _Response(b'{"items": [], "total": 0}')

        client = rxresume.RxResumeClient("fictional-key", "https://rxresume.example.com")
        with mock.patch.object(rxresume._NO_REDIRECT_OPENER, "open", side_effect=opener), \
                mock.patch.object(rxresume.time, "sleep", lambda seconds: None):
            self.assertEqual(client.list_applications(), [])
        self.assertEqual(len(calls), 2)
        self.assertGreater(calls[1], calls[0])

    def test_two_timeouts_still_report_the_timeout(self):
        from application_autopilot import rxresume

        client = rxresume.RxResumeClient("fictional-key", "https://rxresume.example.com")
        with mock.patch.object(rxresume._NO_REDIRECT_OPENER, "open", side_effect=TimeoutError("timed out")), \
                mock.patch.object(rxresume.time, "sleep", lambda seconds: None):
            with self.assertRaises(rxresume.RxResumeError) as caught:
                client.list_applications()
        self.assertIn("timed out", str(caught.exception))


class EarlierApplicationsTests(unittest.TestCase):
    def test_unreachable_tracker_falls_back_to_the_records_on_this_computer(self):
        from application_autopilot import application_runner
        from application_autopilot.rxresume import RxResumeError

        with mock.patch.object(application_runner, "list_applications_with_fallback",
                               side_effect=RxResumeError("Reactive Resume request timed out.")):
            self.assertEqual(application_runner._remote_application_history_or_none(), [])

    def test_a_rejected_key_still_stops_the_application(self):
        from application_autopilot import application_runner
        from application_autopilot.rxresume import RxResumeError

        with mock.patch.object(application_runner, "list_applications_with_fallback",
                               side_effect=RxResumeError("Reactive Resume returned HTTP 401 for a read-only request.")):
            with self.assertRaises(RxResumeError):
                application_runner._remote_application_history_or_none()


class BriefQuestionTests(unittest.TestCase):
    def test_queue_brief_keeps_posting_requirements_out_of_the_questions(self):
        from application_autopilot.application_preparation import QUEUE_MODE_OUTPUT

        text = QUEUE_MODE_OUTPUT.format(output_dir="drafts", output_resume="cv", output_letter="letter", language="German")
        questions_rule = next(line for line in text.splitlines() if line.startswith("4. `open_questions.md`"))
        self.assertIn("is not a question", questions_rule)
        self.assertIn("security check", questions_rule)


if __name__ == "__main__":
    unittest.main()
