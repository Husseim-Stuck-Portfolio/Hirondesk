"""Discover jobs: a record of the roles you reviewed on the master list, with each decision and its date. No Streamlit here.

A decision is kept under the role's master-list key (built from the posting address), in the private data folder,
so it outlives 🧹 Clear list and a later scan that finds the same posting again: a role marked not appropriate stays
below the others. The record also feeds the activity report (postings reviewed). Nothing here sends anything.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone

from application_autopilot import discovery_scan, file_lock
from application_autopilot.private_store import data_dir, load_json, save_json

REVIEWS_FILE = "discovery_reviews.json"
LOCK_FILE = "discovery_reviews.lock"
MAX_ENTRIES = 5000  # the oldest decisions leave the record beyond this
DECISIONS = {
    "not_appropriate": "Not appropriate",
    "pipeline": "Added to pipeline",
    "shortlisted": "Shortlisted",
    "saved_for_later": "Saved for later",
}
MOVED_BACK = "moved_back"  # a not-appropriate role moved back up: kept in the history only


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def _locked(directory=None):
    folder = data_dir(directory)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with open(folder / LOCK_FILE, "a+") as lock:
        file_lock.lock(lock)
        yield


def key_of(item: dict) -> str:
    """The role's master-list key: the one the list keeps, or the same one built from the posting."""
    return str((item.get("discovery") or {}).get("key") or discovery_scan._scan_record_key(item) or "")


def load(directory=None) -> dict[str, dict]:
    value = load_json(REVIEWS_FILE, {}, directory)
    return {str(key): entry for key, entry in value.items() if isinstance(entry, dict)} if isinstance(value, dict) else {}


def _save(entries: dict[str, dict], directory=None) -> None:
    if len(entries) > MAX_ENTRIES:
        newest = sorted(entries.items(), key=lambda pair: str(pair[1].get("decided_at") or ""), reverse=True)
        entries = dict(newest[:MAX_ENTRIES])
    save_json(REVIEWS_FILE, entries, directory)


def decision(entries: dict[str, dict], item: dict) -> str:
    """The current decision on this role ("" when there is none)."""
    return str((entries.get(key_of(item)) or {}).get("decision") or "")


def decided_on(entry: dict) -> str:
    """The local day of the decision (YYYY-MM-DD), as the activity report counts it; "" when unknown."""
    try:
        return datetime.fromisoformat(str(entry.get("decided_at") or "")).astimezone().date().isoformat()
    except ValueError:
        return ""


def record(items: list[dict], decision_name: str, directory=None) -> int:
    """Record a decision on these roles (the newest decision counts). Returns how many roles were recorded."""
    if decision_name not in DECISIONS:
        raise ValueError(f"Unknown decision: {decision_name}")
    stamp = _now()
    count = 0
    with _locked(directory):
        entries = load(directory)
        for item in items:
            key = key_of(item)
            if not key:
                continue
            entry = entries.get(key) or {"history": []}
            entry.update({
                "title": str(item.get("title") or ""),
                "company": str(item.get("company") or item.get("company_name") or ""),
                "location": str(item.get("location") or ""),
                "url": str(item.get("url") or ""),
                "source": ", ".join(str(name) for name in (item.get("source_names") or [item.get("source")]) if name),
                "decision": decision_name,
                "decided_at": stamp,
            })
            entry["history"] = [*entry.get("history", []), {"decision": decision_name, "at": stamp}][-20:]
            entries[key] = entry
            count += 1
        _save(entries, directory)
    return count


def move_back(key: str, directory=None) -> bool:
    """Undo "not appropriate": the role goes back up the master list. The history keeps both steps."""
    with _locked(directory):
        entries = load(directory)
        entry = entries.get(key)
        if not entry or entry.get("decision") != "not_appropriate":
            return False
        stamp = _now()
        entry["decision"] = ""
        entry["decided_at"] = stamp
        entry["history"] = [*entry.get("history", []), {"decision": MOVED_BACK, "at": stamp}][-20:]
        _save(entries, directory)
    return True


def reviewed(entries: dict[str, dict]) -> list[dict]:
    """Every role with a current decision, oldest decision first (for the activity report)."""
    rows = [dict(entry, key=key) for key, entry in entries.items() if entry.get("decision") in DECISIONS]
    return sorted(rows, key=lambda entry: str(entry.get("decided_at") or ""))
