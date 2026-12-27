"""Discover jobs: searching the job sources and merging what they find. No Streamlit here.

The Discover page shows progress and results; this module does the searching, so it can also run
without the dashboard.
"""

from __future__ import annotations

import time

from application_autopilot.db import canonicalize_url
from application_autopilot.location_search import display_place, matches_selected_places, place_aliases
from application_autopilot.public_job_apis import PUBLIC_SOURCES
from application_autopilot.sources import (
    BOARD_PROVIDERS,
    SourceError,
    arbeitnow_search_jobs,
    englishjobs_search_jobs,
    greenhouse_jobs,
    hiringcafe_search_jobs,
    public_job_feed,
)


class _NoProgress:
    """Progress that shows nothing, for runs without the dashboard."""

    def __init__(self, total: int) -> None:
        self.total = total

    def advance(self, detail: str = "") -> None:
        return None

    def finish(self) -> None:
        return None


def _preview_job(job: dict) -> dict:
    source = str(job.get("source") or "")
    if source == "arbeitnow":
        return {
            "title": job.get("title", ""),
            "company": job.get("company_name", ""),
            "location": job.get("location", ""),
            "workplace_type": "Remote" if job.get("remote") else "",
            "employment_type": job.get("job_types", ""),
            "url": job.get("url", ""),
            "description_text": job.get("description", ""),
            "matched_search_terms": job.get("matched_search_terms", []),
        }
    if source == "hiringcafe":
        return {
            "title": job.get("title", ""),
            "company": job.get("company", ""),
            "location": job.get("location", ""),
            "workplace_type": job.get("workplaceType", ""),
            "employment_type": ", ".join(job.get("employmentTypes", [])) if isinstance(job.get("employmentTypes"), list) else "",
            "url": job.get("applyUrl") or job.get("url") or "",
            "description_text": job.get("description_text") or job.get("description") or "",
            "matched_search_terms": job.get("matched_search_terms", []),
        }
    return job



def _record_matches_search(
    record: dict,
    keyword: str,
    region: str,
    location_filter: str = "",
    *,
    selected_places: list[dict] | None = None,
    radius_by_id: dict[str, int] | None = None,
    remote_places: list[dict] | None = None,
) -> bool:
    title = str(record.get("title") or "")
    location = str(record.get("location") or "")
    description = str(record.get("description_text") or "")
    workplace = str(record.get("workplace_type") or "")
    posting_text = " ".join((title, location, description, workplace)).casefold()
    query_tokens = [token for token in keyword.casefold().split() if token]
    if query_tokens and not all(token in posting_text for token in query_tokens):
        return False
    location_text = location.casefold()
    remote_terms = ("remote", "home office", "home-office", "homeoffice", "fully remote", "fully-remote")
    remote_exclusions = ("not remote", "no remote", "not fully remote", "remote work is not", "remote work isn't")
    is_remote = any(token in posting_text for token in remote_terms) and not any(token in posting_text for token in remote_exclusions)
    location_filter = " ".join(str(location_filter or "").split()).casefold()
    if region in {"local", "country"}:
        if remote_places and is_remote and matches_selected_places(record, remote_places, include_description=True):
            return True  # "Also remote jobs in my countries"
        if selected_places:
            return matches_selected_places(record, selected_places, radius_by_id=radius_by_id, include_description=is_remote)
        return bool(location_filter) and (
            location_filter in location_text or (is_remote and location_filter in posting_text)
        )
    if region == "region_remote":
        if not is_remote:
            return False
        if selected_places:
            return matches_selected_places(record, selected_places, radius_by_id=radius_by_id, include_description=True)
        return not location_filter or location_filter in posting_text
    if region == "worldwide_remote":
        global_terms = ("worldwide", "world-wide", "global remote", "anywhere", "work from anywhere", "remote anywhere")
        anywhere_terms = ("work from anywhere", "remote anywhere", "remote from anywhere", "anywhere in the world")
        global_remote = any(term in posting_text for term in global_terms) and (is_remote or any(term in posting_text for term in anywhere_terms))
        return global_remote and (not selected_places or matches_selected_places(record, selected_places, radius_by_id=radius_by_id, include_description=True))
    return True



def _scan_record_key(candidate: dict) -> str | None:
    """The key that makes two scan results the same posting, or None for a result without a URL."""
    url = str(_preview_job(candidate).get("url") or "")
    if not url:
        return None
    if str(candidate.get("source") or "") == "englishjobs_de" and candidate.get("source_key"):
        return f"englishjobs_de:{candidate['source_key']}"
    try:
        return canonicalize_url(url)
    except ValueError:
        return f"{candidate.get('source')}:{candidate.get('source_key') or candidate.get('id')}"


def _merge_scan_record(results: dict[str, dict], candidate: dict, terms: list[str]) -> None:
    url = str(_preview_job(candidate).get("url") or "")
    key = _scan_record_key(candidate)
    if key is None:
        return
    if key not in results:
        item = dict(candidate)
        item["matched_search_terms"] = list(candidate.get("matched_search_terms") or terms)
        item["source_names"] = [str(candidate.get("source") or "")]
        item["autopilot_sources"] = [{
            "source": str(candidate.get("source") or ""),
            "source_key": str(candidate.get("source_key") or candidate.get("id") or url),
            "source_payload": candidate.get("source_payload") if isinstance(candidate.get("source_payload"), dict) else {},
        }]
        results[key] = item
        return
    existing = results[key]
    existing["matched_search_terms"] = list(dict.fromkeys(existing.get("matched_search_terms", []) + terms))
    source = str(candidate.get("source") or "")
    if source and source not in existing.get("source_names", []):
        existing["source_names"].append(source)
    new_source = {
        "source": source,
        "source_key": str(candidate.get("source_key") or candidate.get("id") or url),
        "source_payload": candidate.get("source_payload") if isinstance(candidate.get("source_payload"), dict) else {},
    }
    if new_source not in existing["autopilot_sources"]:
        existing["autopilot_sources"].append(new_source)


def _merge_scan_results(merged: dict[str, dict], records: list[dict]) -> int:
    """Fold one phrase's results into the results so far; a posting found again keeps every phrase and
    source that found it. Returns how many postings were new."""
    new = 0
    for record in records:
        key = _scan_record_key(record)
        if key is None:
            continue
        if key not in merged:
            merged[key] = record
            new += 1
            continue
        existing = merged[key]
        existing["matched_search_terms"] = list(dict.fromkeys([*existing.get("matched_search_terms", []), *record.get("matched_search_terms", [])]))
        for name in record.get("source_names", []):
            if name not in existing.setdefault("source_names", []):
                existing["source_names"].append(name)
        for source in record.get("autopilot_sources", []):
            if source not in existing.setdefault("autopilot_sources", []):
                existing["autopilot_sources"].append(source)
    return new


# Sources searched once per phrase, and how many phrases each may take per scan (to stay polite to them).
PHRASE_SOURCE_LIMITS = {"Arbeitnow public API": None, "HiringCafe read-only search": 5, "EnglishJobs.de public search": 12}
PHRASE_SOURCE_LIMITS.update({source.label: source.phrase_limit for source in PUBLIC_SOURCES if source.search})


def scan_in_order(
    search_terms: list[str],
    region: str,
    selected_sources: set[str],
    selected_boards: list[dict],
    selected_feeds: list[dict],
    location_filter: str = "",
    *,
    progress=None,
    on_step=None,
    on_kept=None,
    **places,
) -> dict:
    """Search the phrases one after another, in the order given, then company boards and feeds once.

    `on_step(done, total, text)` is called before each step and `on_kept(state)` after it, with the results so far,
    so a caller can show them and keep them if the run stops. Returns the final state:
    {"results", "failures", "summary", "done", "total"}."""
    phrase_sources = {source for source in selected_sources if source in PHRASE_SOURCE_LIMITS}
    whole_list_sources = selected_sources - phrase_sources
    steps = count_steps(search_terms, selected_sources)
    merged: dict[str, dict] = {}
    failures: list[str] = []
    summary: list[str] = []
    state = {"results": [], "failures": failures, "summary": summary, "done": 0, "total": steps}

    def keep(done: int, found: list[dict], label: str) -> None:
        new = _merge_scan_results(merged, found)
        summary.append(f"{label}: {len(found)} found, {new} new, {len(found) - new} already found by an earlier phrase")
        state.update(results=list(merged.values()), done=done)
        if on_kept:
            on_kept({**state, "failures": list(failures), "summary": list(summary)})

    done = 0
    if phrase_sources:
        for index, term in enumerate(search_terms):
            sources = {source for source in phrase_sources if PHRASE_SOURCE_LIMITS[source] is None or index < PHRASE_SOURCE_LIMITS[source]}
            if on_step:
                on_step(done, steps, f"Phrase {index + 1} of {len(search_terms)}: {term} · {len(merged)} unique role(s) so far")
            found, found_failures = scan_sources([term], region, sources, [], [], location_filter, progress=progress, **places) if sources else ([], [])
            failures.extend(found_failures)
            done += 1
            keep(done, found, term)
        for source, limit in PHRASE_SOURCE_LIMITS.items():
            if source in phrase_sources and limit is not None and len(search_terms) > limit:
                failures.append(f"{source.split(' ')[0]} searched the first {limit} phrases only. To cover the others, tick only those and search again.")
    if whole_list_sources:
        if on_step:
            on_step(done, steps, f"Company boards and feeds · {len(merged)} unique role(s) so far")
        found, found_failures = scan_sources(search_terms, region, whole_list_sources, selected_boards, selected_feeds, location_filter, progress=progress, **places)
        failures.extend(found_failures)
        done += 1
        keep(done, found, "Company boards and feeds")
    state.update(results=list(merged.values()), done=done)
    return state


BLOCK_PAUSE_SECONDS = 60  # between blocks of requests to a source with a limit, in the each-place-and-phrase mode


def scan_passes(region: str, selected_places: list[dict] | None = None, radius_by_id: dict[str, int] | None = None,
                remote_places: list[dict] | None = None) -> list[dict]:
    """The places searched one at a time: each city, region or country on its own, then remote roles in the chosen
    countries as one more pass. "Remote only, from anywhere" is a single pass."""
    radius_by_id = radius_by_id or {}
    passes = [{"label": display_place(place), "location_filter": display_place(place), "selected_places": [place],
               "radius_by_id": {key: value for key, value in radius_by_id.items() if key == str(place.get("id"))}, "remote_places": []}
              for place in selected_places or []]
    if remote_places:
        passes.append({"label": "Remote in " + ", ".join(display_place(place) for place in remote_places), "location_filter": "",
                       "selected_places": [], "radius_by_id": {}, "remote_places": list(remote_places)})
    if not passes:
        passes.append({"label": "Remote, anywhere" if region == "worldwide_remote" else "Anywhere", "location_filter": "",
                       "selected_places": [], "radius_by_id": {}, "remote_places": []})
    return passes


def count_each_steps(search_terms: list[str], selected_sources: set[str], passes: list[dict]) -> int:
    """Steps of the each-place-and-phrase mode: one per place and phrase, plus one for boards and feeds."""
    phrase_sources = {source for source in selected_sources if source in PHRASE_SOURCE_LIMITS}
    return (len(passes) * len(search_terms) if phrase_sources else 0) + (1 if selected_sources - phrase_sources else 0)


def _wait(seconds: int, on_wait=None) -> None:
    """Wait a second at a time, so a caller can show the countdown (and the dashboard can stop the run)."""
    for remaining in range(int(seconds), 0, -1):
        if on_wait:
            on_wait(remaining)
        time.sleep(1)


def scan_each(
    search_terms: list[str],
    region: str,
    selected_sources: set[str],
    selected_boards: list[dict],
    selected_feeds: list[dict],
    location_filter: str = "",
    *,
    selected_places: list[dict] | None = None,
    radius_by_id: dict[str, int] | None = None,
    remote_places: list[dict] | None = None,
    progress=None,
    on_step=None,
    on_kept=None,
    on_wait=None,
    pause_seconds: int = BLOCK_PAUSE_SECONDS,
    wait=None,
) -> dict:
    """Search each place and each phrase once, so the return of every combination shows.

    A source with a limit per scan (PHRASE_SOURCE_LIMITS) never gets more requests in a row than that limit: after a
    block, the run waits `pause_seconds`, then goes on, so every phrase is still covered. Company boards and feeds are
    read once at the end, as in a normal scan. Returns {"results", "failures", "summary", "combinations", "done", "total"};
    each combination is {"place", "phrase", "found", "new"}, where new means not found by an earlier combination."""
    wait = wait or _wait
    phrase_sources = {source for source in selected_sources if source in PHRASE_SOURCE_LIMITS}
    whole_list_sources = selected_sources - phrase_sources
    passes = scan_passes(region, selected_places, radius_by_id, remote_places)
    steps = count_each_steps(search_terms, selected_sources, passes)
    merged: dict[str, dict] = {}
    failures: list[str] = []
    summary: list[str] = []
    combinations: list[dict] = []
    in_a_row = {source: 0 for source in phrase_sources if PHRASE_SOURCE_LIMITS[source]}
    state = {"results": [], "failures": failures, "summary": summary, "combinations": combinations, "done": 0, "total": steps}

    def keep(done: int) -> None:
        state.update(results=list(merged.values()), done=done)
        if on_kept:
            on_kept({**state, "failures": list(failures), "summary": list(summary), "combinations": list(combinations)})

    done = 0
    if phrase_sources:
        for scan_pass in passes:
            for term in search_terms:
                full = [source for source, count in in_a_row.items() if count >= PHRASE_SOURCE_LIMITS[source]]
                if full:
                    names = " and ".join(f"{source.split(' ')[0]} ({PHRASE_SOURCE_LIMITS[source]} in a row)" for source in sorted(full))
                    if on_step:
                        on_step(done, steps, f"Pausing {pause_seconds} s to stay within the limits of {names}…")
                    wait(pause_seconds, on_wait)
                    for source in full:
                        in_a_row[source] = 0
                if on_step:
                    on_step(done, steps, f"{scan_pass['label']} · {term} · {len(merged)} unique role(s) so far")
                found, found_failures = scan_sources(
                    [term], region, phrase_sources, [], [], scan_pass["location_filter"], progress=progress,
                    selected_places=scan_pass["selected_places"], radius_by_id=scan_pass["radius_by_id"], remote_places=scan_pass["remote_places"],
                )
                for source in in_a_row:
                    in_a_row[source] += 1
                failures.extend(f"{scan_pass['label']}: {item}" for item in found_failures)
                new = _merge_scan_results(merged, found)
                combinations.append({"place": scan_pass["label"], "phrase": term, "found": len(found), "new": new})
                summary.append(f"{scan_pass['label']} · {term}: {len(found)} found, {new} new")
                done += 1
                keep(done)
    if whole_list_sources:
        if on_step:
            on_step(done, steps, f"Company boards and feeds · {len(merged)} unique role(s) so far")
        found, found_failures = scan_sources(search_terms, region, whole_list_sources, selected_boards, selected_feeds, location_filter,
                                             progress=progress, selected_places=selected_places, radius_by_id=radius_by_id, remote_places=remote_places)
        failures.extend(found_failures)
        new = _merge_scan_results(merged, found)
        summary.append(f"Company boards and feeds: {len(found)} found, {new} new")
        done += 1
        keep(done)
    state.update(results=list(merged.values()), done=done)
    return state


def count_steps(search_terms: list[str], selected_sources: set[str]) -> int:
    """Steps of a phrase-by-phrase run: one per phrase (when a per-phrase source is selected), plus one for boards and feeds."""
    phrase_sources = {source for source in selected_sources if source in PHRASE_SOURCE_LIMITS}
    return (len(search_terms) if phrase_sources else 0) + (1 if selected_sources - phrase_sources else 0)


def _location_query_variants(places: list[dict], fallback: str = "") -> list[str]:
    if not places:
        return [fallback] if fallback else [""]
    variants: list[str] = []
    seen: set[str] = set()
    for place in places:
        for alias in place_aliases(place)[:4]:
            key = alias.casefold()
            if len(alias.strip()) >= 3 and key not in seen:
                seen.add(key)
                variants.append(alias)
    return variants or [fallback]


def scan_sources(
    search_terms: list[str],
    region: str,
    selected_sources: set[str],
    selected_boards: list[dict],
    selected_feeds: list[dict],
    location_filter: str = "",
    *,
    selected_places: list[dict] | None = None,
    radius_by_id: dict[str, int] | None = None,
    remote_places: list[dict] | None = None,
    progress=None,
) -> tuple[list[dict], list[str]]:
    """Search the selected sources once for these phrases. Returns (merged results, failure messages).

    `progress(total)` may return an object with `advance(detail)` and `finish()`: the dashboard shows a bar with it."""
    merged: dict[str, dict] = {}
    failures: list[str] = []
    selected_places = selected_places or []
    radius_by_id = radius_by_id or {}
    remote_places = remote_places or []
    location_variants = _location_query_variants(selected_places, location_filter)
    # Remote jobs in the chosen countries: let the source pre-filter keep postings naming the country
    # in any of its languages ("Deutschland", "Germany"…); _record_matches_search decides precisely.
    for country in remote_places:
        location_variants += [alias for alias in place_aliases(country) if alias.casefold() not in {item.casefold() for item in location_variants}]
    location_query = "; ".join(item for item in location_variants if item)
    source_region = "region_remote" if selected_places and region == "worldwide_remote" else region
    progress = (progress or _NoProgress)((
        (len(search_terms) if "Arbeitnow public API" in selected_sources else 0)
        + (len(selected_boards) if "Saved company boards" in selected_sources else 0)
        + (len(selected_feeds) if "Configured public feeds" in selected_sources else 0)
        + (len(search_terms[:5]) if "HiringCafe read-only search" in selected_sources else 0)
        + (len(search_terms[:12]) if "EnglishJobs.de public search" in selected_sources else 0)
        + sum(len(search_terms[:source.phrase_limit] if source.search and source.phrase_limit else search_terms) if source.search else 1
              for source in PUBLIC_SOURCES if source.label in selected_sources)
    ))
    if "Arbeitnow public API" in selected_sources:
        for term in search_terms:
            progress.advance(f"Arbeitnow · {term}")
            try:
                for item in arbeitnow_search_jobs(term, region=source_region, limit=25, location=location_query):
                    preview = _preview_job({**item, "source": "arbeitnow"})
                    if not _record_matches_search(
                        preview, term, region, location_filter,
                        selected_places=selected_places, radius_by_id=radius_by_id, remote_places=remote_places,
                    ):
                        continue
                    item["source"] = "arbeitnow"
                    item["source_key"] = str(item.get("slug") or "")
                    item["matched_search_terms"] = [term]
                    _merge_scan_record(merged, item, [term])
            except (SourceError, ValueError) as exc:
                failures.append(f"Arbeitnow · {term}: {exc}")
    for board in selected_boards if "Saved company boards" in selected_sources else []:
        provider = str(board.get("provider") or "")
        slug = str(board.get("slug") or "")
        progress.advance(str(board.get("company") or slug))
        try:
            fetch = BOARD_PROVIDERS.get(provider, greenhouse_jobs)
            records = fetch(slug, company=str(board.get("company") or slug))
            for record in records:
                matched = [term for term in search_terms if _record_matches_search(
                    record, term, region, location_filter,
                    selected_places=selected_places, radius_by_id=radius_by_id, remote_places=remote_places,
                )]
                if matched:
                    record["matched_search_terms"] = matched
                    _merge_scan_record(merged, record, matched)
        except (SourceError, ValueError) as exc:
            failures.append(f"{board.get('company') or slug}: {exc}")
    for feed in selected_feeds if "Configured public feeds" in selected_sources else []:
        progress.advance(str(feed.get("name") or "Public feed"))
        try:
            feed_records = public_job_feed(str(feed.get("url") or ""), str(feed.get("name") or "Public job feed"))
            for record in feed_records:
                matches = [term for term in search_terms if _record_matches_search(
                    record, term, region, location_filter,
                    selected_places=selected_places, radius_by_id=radius_by_id, remote_places=remote_places,
                )]
                if matches:
                    record["matched_search_terms"] = matches
                    _merge_scan_record(merged, record, matches)
        except (SourceError, ValueError) as exc:
            failures.append(f"{feed.get('name') or 'Public feed'}: {exc}")
    if "HiringCafe read-only search" in selected_sources:
        for term in search_terms[:5]:
            progress.advance(f"HiringCafe · {term}")
            try:
                hiringcafe_location = "; ".join(display_place(place) for place in [*selected_places, *remote_places]) or location_filter
                for item in hiringcafe_search_jobs(term, limit=15, region=source_region, location=hiringcafe_location):
                    preview = _preview_job({**item, "source": "hiringcafe"})
                    if _record_matches_search(
                        preview, term, region, location_filter,
                        selected_places=selected_places, radius_by_id=radius_by_id, remote_places=remote_places,
                    ):
                        item["source"] = "hiringcafe"
                        item["source_key"] = str(item.get("id") or "")
                        item["matched_search_terms"] = [term]
                        _merge_scan_record(merged, item, [term])
            except (SourceError, ValueError) as exc:
                failures.append(f"HiringCafe · {term}: {exc}")
    if "EnglishJobs.de public search" in selected_sources:
        selected_englishjobs_terms = search_terms[:12]
        for term in selected_englishjobs_terms:
            progress.advance(f"EnglishJobs.de · {term}")
            try:
                for item in englishjobs_search_jobs(term, region=region, limit=30):
                    preview = _preview_job(item)
                    if _record_matches_search(
                        preview, term, region, location_filter,
                        selected_places=selected_places, radius_by_id=radius_by_id, remote_places=remote_places,
                    ):
                        item["matched_search_terms"] = [term]
                        _merge_scan_record(merged, item, [term])
            except (SourceError, ValueError) as exc:
                failures.append(f"EnglishJobs.de · {term}: {exc}")
        if len(search_terms) > len(selected_englishjobs_terms):
            failures.append("EnglishJobs.de runs at most 12 selected phrases per scan. Run another scan with different phrases selected to cover the rest.")
    for source in PUBLIC_SOURCES:
        if source.label not in selected_sources:
            continue
        name = source.label.split(" (")[0]
        if source.search:
            terms = search_terms[:source.phrase_limit] if source.phrase_limit else search_terms
            for term in terms:
                progress.advance(f"{name} · {term}")
                try:
                    records = source.search(term, selected_places=selected_places, radius_by_id=radius_by_id,
                                            remote_places=remote_places, location_filter=location_filter)
                except (SourceError, ValueError) as exc:
                    failures.append(f"{name} · {term}: {exc}")
                    continue
                for record in records:
                    if _record_matches_search(
                        record, term, region, location_filter,
                        selected_places=selected_places, radius_by_id=radius_by_id, remote_places=remote_places,
                    ):
                        record["matched_search_terms"] = [term]
                        _merge_scan_record(merged, record, [term])
            if len(search_terms) > len(terms):
                failures.append(f"{name} searched the first {len(terms)} phrases only. To cover the others, tick only those and search again.")
        elif source.fetch_all:
            progress.advance(name)
            try:
                records = source.fetch_all(selected_places=selected_places, remote_places=remote_places, region=region)
            except (SourceError, ValueError) as exc:
                failures.append(f"{name}: {exc}")
                continue
            for record in records:
                matched = [term for term in search_terms if _record_matches_search(
                    record, term, region, location_filter,
                    selected_places=selected_places, radius_by_id=radius_by_id, remote_places=remote_places,
                )]
                if matched:
                    record["matched_search_terms"] = matched
                    _merge_scan_record(merged, record, matched)
    progress.finish()
    return list(merged.values()), failures
