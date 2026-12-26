"""How long Hirondesk's longer tasks took on this computer, to estimate the time left next time.

Only task names and durations in seconds are kept, in the private data folder. Nothing leaves the computer.
"""

from __future__ import annotations

import json
import os
import statistics
import tempfile
from pathlib import Path

ESTIMATES_FILE = "progress_estimates.json"
KEEP = 10  # the last few runs of each task are enough for a typical duration


def _data_dir(directory=None) -> Path:
    if directory:
        return Path(directory).expanduser()
    configured = os.environ.get("APPLICATION_AUTOPILOT_DATA_DIR")
    return Path(configured).expanduser() if configured else Path.cwd() / ".application-autopilot"


def _load(folder: Path) -> dict:
    try:
        value = json.loads((folder / ESTIMATES_FILE).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def record_duration(task: str, seconds: float, directory=None) -> None:
    """Remember one finished run of `task`. A failure to save is not worth stopping the task for."""
    if seconds <= 0:
        return
    folder = _data_dir(directory)
    try:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        state = _load(folder)
        runs = [float(item) for item in state.get(task, []) if isinstance(item, (int, float))]
        state[task] = [*runs, round(float(seconds), 1)][-KEEP:]
        descriptor, temp = tempfile.mkstemp(prefix=".progress-", dir=folder)
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(state, stream, indent=2)
        os.chmod(temp, 0o600)
        os.replace(temp, folder / ESTIMATES_FILE)
    except OSError:
        return


def typical_seconds(task: str, directory=None) -> tuple[float | None, int]:
    """The median duration of the remembered runs of `task`, and how many runs it is based on."""
    runs = [float(item) for item in _load(_data_dir(directory)).get(task, []) if isinstance(item, (int, float))]
    return (statistics.median(runs), len(runs)) if runs else (None, 0)


def remaining_seconds(done: int, total: int, elapsed: float, typical_step: float | None = None) -> float | None:
    """Time left for a task of `total` steps: from the pace so far, or before the first step from earlier runs."""
    left = max(total - done, 0)
    if done > 0:
        return elapsed / done * left
    if typical_step:
        return max(typical_step * total - elapsed, 0.0)
    return None


def describe(seconds: float) -> str:
    """A rounded, readable duration: 'a few seconds', 'about 40 s', 'about 3 min'."""
    if seconds < 10:
        return "a few seconds"
    if seconds < 55:
        return f"about {max(5, int(round(seconds / 5.0)) * 5)} s"
    return f"about {max(1, int(round(seconds / 60.0)))} min"
