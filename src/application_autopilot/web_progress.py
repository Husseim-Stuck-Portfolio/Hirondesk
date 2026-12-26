"""A small progress bar for tasks with countable steps, with an estimate of the time left."""

from __future__ import annotations

import time

import streamlit as st

from application_autopilot import progress_estimates


class StepProgress:
    """Show `label · step 3 of 9 · detail · about 40 s left` while a task runs.

    Call `advance(detail)` before each step and `finish()` at the end. The time per step is remembered
    under `task`, so the next run can estimate the time left before its first step is done."""

    def __init__(self, label: str, total: int, task: str = "", directory=None) -> None:
        self.label, self.total, self.task, self.directory = label, max(int(total), 1), task, directory
        self.done = -1  # advance() moves to step 0 first
        self.started = time.monotonic()
        self.typical_step = progress_estimates.typical_seconds(task, directory)[0] if task else None
        self.bar = st.progress(0.0, text=f"{label} · starting…")

    def text(self, detail: str = "") -> str:
        done = max(self.done, 0)
        parts = [self.label, f"step {min(done + 1, self.total)} of {self.total}"]
        if detail:
            parts.append(detail)
        left = progress_estimates.remaining_seconds(done, self.total, time.monotonic() - self.started, self.typical_step)
        if left is not None:
            parts.append(f"{progress_estimates.describe(left)} left")
        return " · ".join(parts)

    def advance(self, detail: str = "") -> None:
        self.done = min(self.done + 1, self.total)
        self.bar.progress(min(self.done / self.total, 1.0), text=self.text(detail))

    def finish(self) -> None:
        elapsed = time.monotonic() - self.started
        if self.task and self.done >= 0:
            progress_estimates.record_duration(self.task, elapsed / self.total, self.directory)
        self.bar.empty()


def elapsed_progress(label: str, started_epoch: float, task: str, directory=None, unit: str = "runs") -> None:
    """For a task without countable steps (an AI draft): time so far against the typical time of earlier runs."""
    elapsed = max(time.time() - started_epoch, 0.0)
    typical, runs = progress_estimates.typical_seconds(task, directory)
    so_far = progress_estimates.describe(elapsed).removeprefix("about ")
    if not typical:
        st.caption(f"⏳ {label} · {so_far} so far · Hirondesk shows an estimate after the first one finishes.")
        return
    if elapsed >= typical:
        st.progress(0.95, text=f"{label} · {so_far} so far · taking longer than your usual {progress_estimates.describe(typical).removeprefix('about ')}")
        return
    st.progress(min(elapsed / typical, 0.95),
                text=f"{label} · {so_far} so far · {progress_estimates.describe(typical - elapsed)} left (estimate from your last {runs} {unit})")
