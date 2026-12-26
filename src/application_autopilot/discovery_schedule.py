"""Discover jobs: run the search queue on a schedule, also while the dashboard is closed. No Streamlit here.

Nothing runs until you turn the schedule on in Discover jobs (or with `hirondesk discover schedule install`).
It then runs `python -m application_autopilot --data-dir <folder> discover run-queue` on the days and at the time
you chose: with a launchd agent on macOS (a run missed while the Mac slept happens when it wakes) and with a
Task Scheduler task on Windows (it runs when the computer is on at that time). The searches send the same requests
as pressing Run queue.
"""

from __future__ import annotations

import os
import plistlib
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from application_autopilot import discovery_master
from application_autopilot.private_store import data_dir, load_json, save_json

SETTINGS_FILE = "discovery_schedule.json"
LOG_FILE = "discovery_queue.log"
AGENT_LABEL = "com.hirondesk.discover-queue"
TASK_NAME = "Hirondesk discover queue"
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
DAY_LABELS = {"mon": "Monday", "tue": "Tuesday", "wed": "Wednesday", "thu": "Thursday", "fri": "Friday", "sat": "Saturday", "sun": "Sunday"}
WEEKDAYS = list(DAYS[:5])


def parse_time(value: str) -> tuple[int, int]:
    """'08:00' → (8, 0). Raises ValueError for anything else."""
    try:
        hours, minutes = (int(part) for part in str(value).strip().split(":"))
    except ValueError:
        raise ValueError("Give the time as HH:MM, for example 08:00.") from None
    if not (0 <= hours <= 23 and 0 <= minutes <= 59):
        raise ValueError("Give the time as HH:MM, for example 08:00.")
    return hours, minutes


def _clean_days(days) -> list[str]:
    chosen = [day for day in DAYS if day in {str(item).strip().lower()[:3] for item in days or []}]
    if not chosen:
        raise ValueError("Choose at least one day.")
    return chosen


def describe(days: list[str], at: str) -> str:
    """'Weekdays at 08:00', 'Every day at 08:00', 'Monday, Thursday at 07:30'."""
    if list(days) == list(DAYS):
        when = "Every day"
    elif list(days) == WEEKDAYS:
        when = "Weekdays"
    else:
        when = ", ".join(DAY_LABELS[day] for day in days)
    return f"{when} at {at}"


def command(directory=None, python: str | None = None) -> list[str]:
    """What the schedule runs."""
    return [python or sys.executable, "-m", "application_autopilot", "--data-dir", str(data_dir(directory)), "discover", "run-queue"]


def load_settings(directory=None) -> dict:
    value = load_json(SETTINGS_FILE, {}, directory)
    return {"enabled": bool(value.get("enabled")), "days": list(value.get("days") or WEEKDAYS), "at": str(value.get("at") or "08:00"),
            "platform": str(value.get("platform") or "")}


def agent_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{AGENT_LABEL}.plist"


def install(days, at: str, directory=None, *, project_root=None, python: str | None = None, platform: str | None = None, run=None) -> dict:
    """Turn the schedule on (or change it). Returns the saved settings."""
    run = run or subprocess.run
    days = _clean_days(days)
    hours, minutes = parse_time(at)
    at = f"{hours:02d}:{minutes:02d}"
    platform = platform or sys.platform
    folder = data_dir(directory)
    if platform == "darwin":
        payload = {
            "Label": AGENT_LABEL,
            "ProgramArguments": command(directory, python),
            "WorkingDirectory": str(Path(project_root or Path.cwd())),
            # launchd counts Sunday as 0, Monday as 1
            "StartCalendarInterval": [{"Weekday": (DAYS.index(day) + 1) % 7, "Hour": hours, "Minute": minutes} for day in days],
            "StandardOutPath": str(folder / LOG_FILE),
            "StandardErrorPath": str(folder / LOG_FILE),
            "ProcessType": "Background",
        }
        path = agent_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        domain = f"gui/{os.getuid()}"
        run(["launchctl", "bootout", domain, str(path)], capture_output=True, check=False)
        path.write_bytes(plistlib.dumps(payload))
        loaded = run(["launchctl", "bootstrap", domain, str(path)], capture_output=True, text=True, check=False)
        if loaded.returncode != 0:
            raise RuntimeError("macOS did not accept the schedule: " + ((loaded.stderr or "").strip() or f"exit {loaded.returncode}"))
    elif platform == "win32":
        program = command(directory, python)
        windowless = Path(program[0]).with_name("pythonw.exe")
        if windowless.is_file():
            program[0] = str(windowless)  # no console window popping up at that time
        created = run(["schtasks", "/Create", "/F", "/TN", TASK_NAME, "/SC", "WEEKLY", "/D", ",".join(day.upper() for day in days),
                       "/ST", at, "/TR", subprocess.list2cmdline(program)], capture_output=True, text=True, check=False)
        if created.returncode != 0:
            raise RuntimeError("Windows did not accept the schedule: " + ((created.stderr or created.stdout or "").strip() or f"exit {created.returncode}"))
    else:
        raise RuntimeError("Scheduled runs are set up for macOS and Windows. On this system, add a line like this to your crontab: "
                           f"{minutes} {hours} * * {','.join(str((DAYS.index(day) + 1) % 7) for day in days)} "
                           + subprocess.list2cmdline(command(directory, python)))
    settings = {"enabled": True, "days": days, "at": at, "platform": platform}
    save_json(SETTINGS_FILE, settings, directory)
    return settings


def remove(directory=None, *, platform: str | None = None, run=None) -> dict:
    """Turn the schedule off. The queue and the master list stay."""
    run = run or subprocess.run
    platform = platform or sys.platform
    if platform == "darwin":
        path = agent_path()
        if path.is_file():
            run(["launchctl", "bootout", f"gui/{os.getuid()}", str(path)], capture_output=True, check=False)
            path.unlink()
    elif platform == "win32":
        run(["schtasks", "/Delete", "/F", "/TN", TASK_NAME], capture_output=True, text=True, check=False)
    settings = {**load_settings(directory), "enabled": False}
    save_json(SETTINGS_FILE, settings, directory)
    return settings


def run_headless(directory=None) -> dict:
    """What the schedule runs: the whole queue into the master list, with one line in the log."""
    outcome = discovery_master.run_queue(directory, label="Scheduled run", pid=os.getpid())
    line = (f"{datetime.now(timezone.utc).isoformat(timespec='seconds')} · {outcome['searches']} search(es) · "
            f"{outcome['found']} role(s) found · {outcome['new']} new · {len(outcome['failures'])} warning(s)\n")
    folder = data_dir(directory)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with open(folder / LOG_FILE, "a", encoding="utf-8") as log:
        log.write(line)
        for failure in outcome["failures"]:
            log.write(f"  {failure}\n")
    return outcome
