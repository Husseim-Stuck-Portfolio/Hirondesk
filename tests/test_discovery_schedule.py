"""Discover jobs: running the search queue on a schedule (system commands are faked; nothing is installed)."""

from __future__ import annotations

import os
import plistlib
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))

from application_autopilot import discovery_master, discovery_scan, discovery_schedule as schedule  # noqa: E402


class FakeRun:
    def __init__(self, returncode=0):
        self.calls, self.returncode = [], returncode

    def __call__(self, args, **kwargs):
        self.calls.append(list(args))
        return SimpleNamespace(returncode=self.returncode, stdout="", stderr="refused" if self.returncode else "")


def _arbeitnow(term, **kwargs):
    return [{"slug": term.replace(" ", "-"), "title": f"{term} role", "company_name": "Example GmbH", "location": "Berlin",
             "url": f"https://jobs.example.com/{term.replace(' ', '-')}"}]


class ScheduleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = Path(self.tmp.name) / "data"
        self.agent = mock.patch.object(schedule, "agent_path", return_value=Path(self.tmp.name) / "LaunchAgents" / "agent.plist")
        self.agent.start()

    def tearDown(self):
        self.agent.stop()
        self.tmp.cleanup()

    @unittest.skipUnless(hasattr(os, "getuid"), "launchd needs a user id (macOS)")
    def test_macos_runs_the_queue_on_the_chosen_days_and_time(self):
        run = FakeRun()
        settings = schedule.install(["mon", "wed", "sun"], "7:30", self.dir, project_root=self.tmp.name, python="/venv/bin/python", platform="darwin", run=run)
        self.assertEqual(settings, {"enabled": True, "days": ["mon", "wed", "sun"], "at": "07:30", "platform": "darwin"})
        plist = plistlib.loads(schedule.agent_path().read_bytes())
        self.assertEqual(plist["ProgramArguments"], ["/venv/bin/python", "-m", "application_autopilot", "--data-dir", str(self.dir), "discover", "run-queue"])
        self.assertEqual(plist["StartCalendarInterval"], [{"Weekday": 1, "Hour": 7, "Minute": 30}, {"Weekday": 3, "Hour": 7, "Minute": 30},
                                                          {"Weekday": 0, "Hour": 7, "Minute": 30}])  # launchd: Sunday is 0
        self.assertEqual(run.calls[-1][:2], ["launchctl", "bootstrap"])
        self.assertEqual(schedule.load_settings(self.dir)["enabled"], True)
        schedule.remove(self.dir, platform="darwin", run=run)
        self.assertFalse(schedule.agent_path().exists())
        self.assertEqual(schedule.load_settings(self.dir)["enabled"], False)

    def test_windows_creates_a_weekly_task(self):
        bin_dir = Path(self.tmp.name) / "My Venv" / "Scripts"
        bin_dir.mkdir(parents=True)
        (bin_dir / "python.exe").write_text("")
        (bin_dir / "pythonw.exe").write_text("")
        run = FakeRun()
        schedule.install(["mon", "fri"], "08:00", self.dir, python=str(bin_dir / "python.exe"), platform="win32", run=run)
        args = run.calls[0]
        self.assertEqual(args[:6], ["schtasks", "/Create", "/F", "/TN", schedule.TASK_NAME, "/SC"])
        self.assertEqual(args[args.index("/D") + 1], "MON,FRI")
        self.assertEqual(args[args.index("/ST") + 1], "08:00")
        task = args[args.index("/TR") + 1]
        self.assertIn('"' + str(bin_dir / "pythonw.exe") + '"', task)  # no console window; quoted because of the space
        self.assertTrue(task.endswith("discover run-queue"))
        schedule.remove(self.dir, platform="win32", run=run)
        self.assertEqual(run.calls[-1][:2], ["schtasks", "/Delete"])

    def test_a_refused_schedule_is_reported_and_not_saved(self):
        with self.assertRaises(RuntimeError):
            schedule.install(["mon"], "08:00", self.dir, platform="win32", run=FakeRun(returncode=1))
        self.assertFalse(schedule.load_settings(self.dir)["enabled"])

    def test_other_systems_get_a_crontab_line(self):
        with self.assertRaises(RuntimeError) as caught:
            schedule.install(["mon", "tue"], "08:15", self.dir, python="/venv/bin/python", platform="linux")
        self.assertIn("15 8 * * 1,2 /venv/bin/python -m application_autopilot --data-dir", str(caught.exception))

    def test_days_and_time_are_checked(self):
        with self.assertRaises(ValueError):
            schedule.install([], "08:00", self.dir, platform="darwin", run=FakeRun())
        with self.assertRaises(ValueError):
            schedule.install(["mon"], "25:00", self.dir, platform="darwin", run=FakeRun())
        self.assertEqual(schedule.describe(list(schedule.DAYS), "08:00"), "Every day at 08:00")
        self.assertEqual(schedule.describe(schedule.WEEKDAYS, "08:00"), "Weekdays at 08:00")
        self.assertEqual(schedule.describe(["mon", "thu"], "07:30"), "Monday, Thursday at 07:30")


class ScheduledRunTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = Path(self.tmp.name)
        discovery_master.add_search({"terms": ["Data Analyst", "BI Analyst"], "region": "local", "sources": {"Arbeitnow public API"},
                                     "location_filter": "Berlin", "name": "Analyst"}, self.dir)
        self.patches = [mock.patch.object(discovery_scan, "arbeitnow_search_jobs", _arbeitnow),
                        mock.patch.object(discovery_scan, "_record_matches_search", lambda *a, **k: True)]
        for patch in self.patches:
            patch.start()

    def tearDown(self):
        for patch in self.patches:
            patch.stop()
        self.tmp.cleanup()

    def test_the_scheduled_command_fills_the_master_list_and_logs_it(self):
        from application_autopilot import cli

        with mock.patch.object(sys, "argv", ["hirondesk", "--data-dir", str(self.dir), "discover", "run-queue"]):
            self.assertEqual(cli.main(), 0)
        self.assertEqual(len(discovery_master.items(self.dir)), 2)
        run = discovery_master.last_run(self.dir)
        self.assertTrue(run["label"].startswith("Scheduled run"))
        self.assertEqual(run["pid"], os.getpid())
        self.assertFalse(discovery_master.is_running(run))  # finished
        self.assertIn("1 search(es) · 2 role(s) found · 2 new", (self.dir / schedule.LOG_FILE).read_text(encoding="utf-8"))

    def test_a_scheduled_run_still_searching_is_told_apart(self):
        discovery_master.start_run("Scheduled run", self.dir, pid=os.getpid())
        self.assertTrue(discovery_master.is_running(discovery_master.last_run(self.dir)))
        discovery_master.start_run("Search", self.dir)  # a dashboard run records no process
        self.assertFalse(discovery_master.is_running(discovery_master.last_run(self.dir)))


class SchedulePageTests(unittest.TestCase):
    def test_turning_the_schedule_on_and_off_on_the_page(self):
        from streamlit.testing.v1 import AppTest

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            run = FakeRun()
            real_install, real_remove = schedule.install, schedule.remove
            with mock.patch.dict(os.environ, {"APPLICATION_AUTOPILOT_DATA_DIR": folder, "HIRONDESK_SRC": str(SRC)}), \
                    mock.patch.object(schedule, "agent_path", return_value=Path(folder) / "agent.plist"), \
                    mock.patch.object(schedule, "install", lambda days, at, directory=None, **kw: real_install(days, at, directory, platform="win32", run=run)), \
                    mock.patch.object(schedule, "remove", lambda directory=None, **kw: real_remove(directory, platform="win32", run=run)):
                discovery_master.add_search({"terms": ["Data Analyst"], "region": "worldwide_remote", "sources": {"Arbeitnow public API"}})
                app = AppTest.from_file(str(Path(__file__).parent / "fixtures" / "discover_master_app.py"), default_timeout=120)
                app.session_state["discovery_work_mode"] = "remote_anywhere"
                app.run()
                app.multiselect(key="discovery_schedule_days").set_value(["mon", "wed"]).run()
                app.button(key="discovery_schedule_on").click().run()
                self.assertFalse(app.exception)
                self.assertTrue(schedule.load_settings()["enabled"])
                self.assertEqual(run.calls[-1][run.calls[-1].index("/D") + 1], "MON,WED")
                self.assertIn("⏰ Run the queue on a schedule · on, Monday, Wednesday at 08:00", [item.label for item in app.expander])
                app.button(key="discovery_schedule_off").click().run()
                self.assertFalse(schedule.load_settings()["enabled"])
                self.assertEqual(run.calls[-1][:2], ["schtasks", "/Delete"])


if __name__ == "__main__":
    unittest.main()
