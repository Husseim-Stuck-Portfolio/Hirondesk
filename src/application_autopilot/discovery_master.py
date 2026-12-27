"""Discover jobs: the search queue and the master list of the roles it finds. No Streamlit here.

A queued search keeps what the Discover page was set to (phrases and skills, places, work mode, sources,
company boards and feeds). Running the queue searches them one after another and adds every role to one
master list, kept in the private data folder: duplicates are merged, and each role remembers which searches
found it and in which run it first appeared. Nothing here sends anything: the searching is in discovery_scan.
"""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

from application_autopilot import discovery_scan, file_lock
from application_autopilot.private_store import data_dir, load_json, save_json

QUEUE_FILE = "discovery_queue.json"
MASTER_FILE = "discovery_master.json"
LOCK_FILE = "discovery_master.lock"
MAX_ITEMS = 2000  # the oldest roles leave the list beyond this
MAX_RUNS = 30
SEARCH_FIELDS = ("terms", "region", "sources", "boards", "feeds", "location_filter", "selected_places", "radius_by_id", "remote_places")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def _locked(directory=None):
    folder = data_dir(directory)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with open(folder / LOCK_FILE, "a+") as lock:
        file_lock.lock(lock)
        yield


# ------------------------------------------------------------------ the queue
def load_queue(directory=None) -> list[dict]:
    value = load_json(QUEUE_FILE, {}, directory)
    searches = value.get("searches") if isinstance(value, dict) else None
    return [item for item in searches or [] if isinstance(item, dict) and item.get("id")]


def _save_queue(searches: list[dict], directory=None) -> None:
    save_json(QUEUE_FILE, {"searches": searches}, directory)


def default_name(terms: list[str], location_filter: str = "", region: str = "") -> str:
    """A short name for a search: its first phrases and where."""
    head = ", ".join(terms[:2]) + (f" +{len(terms) - 2}" if len(terms) > 2 else "")
    where = "remote, anywhere" if region == "worldwide_remote" else (location_filter.split(";")[0].strip() or "")
    return f"{head} · {where}" if where else head


def add_search(search: dict, directory=None) -> dict:
    """Queue a search; it runs after the ones already queued. Returns it with its id and name."""
    terms = [str(term).strip() for term in search.get("terms") or [] if str(term).strip()]
    if not terms:
        raise ValueError("Tick at least one phrase or skill to queue a search.")
    if not search.get("sources"):
        raise ValueError("Choose at least one source to queue a search.")
    entry = {
        "id": uuid.uuid4().hex[:12],
        "terms": list(dict.fromkeys(terms)),
        "region": str(search.get("region") or "local"),
        "sources": sorted({str(item) for item in search.get("sources") or []}),
        "boards": [dict(item) for item in search.get("boards") or [] if isinstance(item, dict)],
        "feeds": [dict(item) for item in search.get("feeds") or [] if isinstance(item, dict)],
        "location_filter": str(search.get("location_filter") or ""),
        "selected_places": [dict(item) for item in search.get("selected_places") or [] if isinstance(item, dict)],
        "radius_by_id": {str(key): int(value or 0) for key, value in (search.get("radius_by_id") or {}).items()},
        "remote_places": [dict(item) for item in search.get("remote_places") or [] if isinstance(item, dict)],
        "mode": "each" if search.get("mode") == "each" else "together",
        "created_at": _now(),
    }
    entry["name"] = str(search.get("name") or "").strip()[:80] or default_name(entry["terms"], entry["location_filter"], entry["region"])
    with _locked(directory):
        searches = load_queue(directory)
        searches.append(entry)
        _save_queue(searches, directory)
    return entry


def remove_search(search_id: str, directory=None) -> None:
    with _locked(directory):
        _save_queue([item for item in load_queue(directory) if item["id"] != search_id], directory)


def move_search(search_id: str, offset: int, directory=None) -> None:
    with _locked(directory):
        searches = load_queue(directory)
        index = next((i for i, item in enumerate(searches) if item["id"] == search_id), None)
        if index is None:
            return
        target = max(0, min(len(searches) - 1, index + offset))
        searches.insert(target, searches.pop(index))
        _save_queue(searches, directory)


def rename_search(search_id: str, name: str, directory=None) -> None:
    with _locked(directory):
        searches = load_queue(directory)
        for item in searches:
            if item["id"] == search_id and str(name).strip():
                item["name"] = str(name).strip()[:80]
        _save_queue(searches, directory)


def describe(search: dict) -> str:
    """One line: how many phrases, where, and which sources."""
    where = "remote, anywhere" if search.get("region") == "worldwide_remote" else (search.get("location_filter") or "no place")
    if search.get("remote_places"):
        where += " · also remote in " + ", ".join(str(place.get("name") or "") for place in search["remote_places"])
    sources = ", ".join(str(source).split(" ")[0] for source in search.get("sources") or [])
    mode = " · each place and phrase separately" if search.get("mode") == "each" else ""
    return f"{len(search.get('terms') or [])} phrase(s) and skill(s) · {where} · {sources}{mode}"


# ------------------------------------------------------------------ the master list
def load_master(directory=None) -> dict:
    value = load_json(MASTER_FILE, {}, directory)
    items = value.get("items") if isinstance(value.get("items"), dict) else {}
    runs = value.get("runs") if isinstance(value.get("runs"), list) else []
    return {"items": items, "runs": runs}


def _save_master(master: dict, directory=None) -> None:
    if len(master["items"]) > MAX_ITEMS:
        newest = sorted(master["items"].items(), key=lambda pair: str((pair[1].get("discovery") or {}).get("last_seen") or ""), reverse=True)
        master["items"] = dict(newest[:MAX_ITEMS])
    master["runs"] = master["runs"][-MAX_RUNS:]
    save_json(MASTER_FILE, master, directory)


def items(directory=None) -> list[dict]:
    """The roles on the master list, newest first. Each keeps its key in ["discovery"]["key"]."""
    master = load_master(directory)
    return sorted(master["items"].values(), key=lambda item: str((item.get("discovery") or {}).get("first_seen") or ""), reverse=True)


def last_run(directory=None) -> dict | None:
    runs = load_master(directory)["runs"]
    return runs[-1] if runs else None


def is_running(run: dict | None) -> bool:
    """A run outside the dashboard that is still searching."""
    return bool(run) and not run.get("finished_at") and bool(run.get("pid")) and file_lock.process_alive(int(run["pid"]))


def is_new(item: dict, run: dict | None) -> bool:
    """Found for the first time in the latest run."""
    return bool(run) and (item.get("discovery") or {}).get("first_run") == run.get("id")


def start_run(label: str, directory=None, *, pid: int | None = None) -> str:
    """Record the start of a run. A run outside the dashboard (the schedule) passes its process id, so the page
    can tell a run that is still searching from one that stopped."""
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:4]
    with _locked(directory):
        master = load_master(directory)
        master["runs"].append({"id": run_id, "label": label, "started_at": _now(), "finished_at": "", "found": 0, "new": 0,
                               "failures": [], "complete": False, "pid": int(pid or 0)})
        _save_master(master, directory)
    return run_id


def add_results(results: list[dict], *, run_id: str, search_name: str, query: str, region: str, directory=None) -> int:
    """Merge roles into the master list. A role found again keeps every phrase, source and search that found it.
    Returns how many roles were not on the list before."""
    stamp = _now()
    new = 0
    with _locked(directory):
        master = load_master(directory)
        for record in results:
            key = discovery_scan._scan_record_key(record)
            if key is None:
                continue
            fresh = key not in master["items"]
            discovery_scan._merge_scan_results(master["items"], [dict(record)] if fresh else [record])
            item = master["items"][key]
            meta = item.get("discovery") if isinstance(item.get("discovery"), dict) else {}
            if fresh:
                new += 1
                meta = {"key": key, "first_seen": stamp, "first_run": run_id, "searches": [], "query": query, "region": region}
            meta["last_seen"] = stamp
            if search_name not in meta["searches"]:
                meta["searches"].append(search_name)
            item["discovery"] = meta
        for run in master["runs"]:
            if run["id"] == run_id:
                run["new"] = int(run.get("new") or 0) + new
        _save_master(master, directory)
    return new


def finish_run(run_id: str, *, found: int, failures: list[str], complete: bool = True, directory=None) -> dict | None:
    with _locked(directory):
        master = load_master(directory)
        run = next((item for item in master["runs"] if item["id"] == run_id), None)
        if run:
            run.update(finished_at=_now(), found=int(found), failures=[str(item) for item in failures][:50], complete=bool(complete))
            _save_master(master, directory)
    return run


def remove(keys: list[str], directory=None) -> int:
    """Take roles off the master list (they were saved for later, for example)."""
    with _locked(directory):
        master = load_master(directory)
        before = len(master["items"])
        for key in keys:
            master["items"].pop(key, None)
        _save_master(master, directory)
        return before - len(master["items"])


def clear(directory=None) -> None:
    """Start a fresh master list. The queue and the run history stay."""
    with _locked(directory):
        master = load_master(directory)
        master["items"] = {}
        _save_master(master, directory)


# ------------------------------------------------------------------ running the queue
def run_queue(directory=None, *, progress=None, on_search=None, on_step=None, on_kept=None, on_wait=None, label: str = "Search queue",
              pid: int | None = None) -> dict:
    """Run every queued search in order and add what each finds to the master list, phrase by phrase,
    so a run that stops keeps what it found. Callbacks let the dashboard show the run:
    on_search(index, count, search), on_step(done, total, text), on_kept(state)."""
    searches = load_queue(directory)
    run_id = start_run(f"{label} · {len(searches)} search(es)", directory, pid=pid)
    failures: list[str] = []
    summary: list[str] = []
    combinations: list[dict] = []
    found_keys: set[str] = set()
    for index, search in enumerate(searches):
        if on_search:
            on_search(index, len(searches), search)
        query = ", ".join(search["terms"][:12])

        def kept(state: dict, search=search, query=query) -> None:
            add_results(state["results"], run_id=run_id, search_name=search["name"], query=query, region=search["region"], directory=directory)
            found_keys.update(key for key in map(discovery_scan._scan_record_key, state["results"]) if key)
            if on_kept:
                on_kept(state)

        places = {"selected_places": search["selected_places"], "radius_by_id": search["radius_by_id"], "remote_places": search["remote_places"]}
        if search.get("mode") == "each":
            state = discovery_scan.scan_each(search["terms"], search["region"], set(search["sources"]), search["boards"], search["feeds"],
                                             search["location_filter"], progress=progress, on_step=on_step, on_kept=kept, on_wait=on_wait, **places)
        else:
            state = discovery_scan.scan_in_order(search["terms"], search["region"], set(search["sources"]), search["boards"], search["feeds"],
                                                 search["location_filter"], progress=progress, on_step=on_step, on_kept=kept, **places)
        failures.extend(f"{search['name']}: {item}" for item in state["failures"])
        summary.extend(f"{search['name']} · {line}" for line in state["summary"])
        combinations.extend({**item, "search": search["name"]} for item in state.get("combinations", []))
    run = finish_run(run_id, found=len(found_keys), failures=failures, directory=directory) or {}
    return {"run_id": run_id, "searches": len(searches), "found": len(found_keys), "new": int(run.get("new") or 0),
            "failures": failures, "summary": summary, "combinations": combinations}
