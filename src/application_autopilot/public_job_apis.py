"""More public job sources for Discover jobs: read-only searches in Germany and Switzerland. No Streamlit here.

Each source returns job records in the shape `public_job_feed` returns (title, company, location, url,
description_text…), so Discover filters, merges and saves them like its other sources. Nothing is sent
until the user ticks a source and runs a scan; NETWORK_BEHAVIOR.md lists what each request contains.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request

from application_autopilot.sources import (
    _NO_REDIRECT_OPENER,
    MAX_RESPONSE_BYTES,
    USER_AGENT,
    SourceError,
    html_to_text,
)

REQUEST_TIMEOUT_SECONDS = 25
LIST_CACHE_SECONDS = 900
_LIST_CACHE: dict[str, tuple[float, list[dict]]] = {}

BUNDESAGENTUR_API_URL = "https://rest.arbeitsagentur.de/jobboerse/jobsuche-service/pc/v6/jobs"
# The public client id that the agency's own job search (arbeitsagentur.de/jobsuche) sends with every search.
BUNDESAGENTUR_CLIENT_ID = "jobboerse-jobsuche"
BUNDESAGENTUR_JOB_URL = "https://www.arbeitsagentur.de/jobsuche/jobdetail/"
JOBROOM_SEARCH_URL = "https://www.job-room.ch/jobadservice/api/jobAdvertisements/_search"
JOBROOM_JOB_URL = "https://www.job-room.ch/job-search/"
GERMANTECHJOBS_URL = "https://germantechjobs.de"
SWISSDEVJOBS_URL = "https://swissdevjobs.ch"
ICTJOBS_POSTS_URL = "https://ictjobs.ch/wp-json/wp/v2/posts"


def _request_json(url: str, label: str, *, body: dict | None = None, headers: dict | None = None) -> object:
    """GET (or POST `body` as JSON) one public URL and return its JSON. Redirects are refused."""
    data = json.dumps(body).encode("utf-8") if body is not None else None
    request_headers = {"Accept": "application/json", "User-Agent": USER_AGENT, **(headers or {})}
    if data is not None:
        request_headers["Content-Type"] = "application/json"
    request = Request(url, data=data, headers=request_headers, method="POST" if data is not None else "GET")
    try:
        with _NO_REDIRECT_OPENER.open(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            raw = response.read(MAX_RESPONSE_BYTES + 1)
    except HTTPError as exc:
        raise SourceError(f"{label} returned HTTP {exc.code}.") from None
    except (URLError, TimeoutError, OSError):
        raise SourceError(f"Could not reach {label}.") from None
    if len(raw) > MAX_RESPONSE_BYTES:
        raise SourceError(f"{label} sent more than the 20 MB safety limit.")
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise SourceError(f"{label} returned something other than JSON.") from None


def _job_record(source: str, key: str, *, title: str, company: str, location: str, url: str, description: str = "",
                workplace: str = "", employment: str = "", published: str = "", payload: dict | None = None) -> dict:
    return {
        "source": source,
        "source_key": key,
        "title": " ".join(title.split()),
        "company": " ".join(company.split()) or "Employer not listed",
        "location": location,
        "url": url,
        "description_text": description,
        "workplace_type": workplace,
        "employment_type": employment,
        "published_at": published,
        "source_payload": payload or {},
    }


def _web_link(value: str) -> str:
    """A plain public http(s) link, or "". Only shown and saved here: the app checks a link again before it opens it."""
    url = str(value or "").strip()
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
        return ""
    return url


def _search_text(query: str, label: str) -> str:
    search = " ".join(str(query or "").split())
    if not search or len(search) > 200:
        raise SourceError(f"{label} search text must contain 1 to 200 characters.")
    return search


# --- Bundesagentur für Arbeit (Germany) -------------------------------------------------------------------

class UnknownPlace(SourceError):
    """The source does not know this place name."""


_BUNDESAGENTUR_PLACE_NAMES: dict[str, str] = {}  # place id → the name the Bundesagentur recognised


def bundesagentur_search_jobs(query: str, *, where: str = "", radius_km: int = 0, limit: int = 50) -> list[dict]:
    """Search the Bundesagentur für Arbeit job board (jobs, not apprenticeships) for one phrase.

    `where` is a German place name, in German ("München", "Bayern"; empty: all of Germany); `radius_km`
    searches around it. Raises UnknownPlace when the agency does not recognise the name."""
    params: dict[str, object] = {"was": _search_text(query, "Bundesagentur"), "angebotsart": 1, "page": 1, "size": max(1, min(int(limit), 100))}
    if where.strip():
        params["wo"] = where.strip()
        if radius_km > 0:
            params["umkreis"] = int(radius_km)
    data = _request_json(f"{BUNDESAGENTUR_API_URL}?{urlencode(params)}", "The Bundesagentur für Arbeit job search",
                         headers={"X-API-Key": BUNDESAGENTUR_CLIENT_ID})
    if not isinstance(data, dict):
        raise SourceError("The Bundesagentur für Arbeit returned an unexpected format.")
    if where.strip() and str((data.get("woOutput") or {}).get("suchmodus") or "").upper() == "UNGUELTIG":
        raise UnknownPlace(f"The Bundesagentur für Arbeit does not recognise the place “{where.strip()}”.")
    records = []
    for item in data.get("ergebnisliste") or []:
        if not isinstance(item, dict):
            continue
        reference = str(item.get("referenznummer") or "").strip()
        title = str(item.get("stellenangebotsTitel") or item.get("titel") or "").strip()
        if not reference or not title:
            continue
        places = []
        for place in item.get("stellenlokationen") or []:
            address = place.get("adresse") if isinstance(place, dict) else None
            if not isinstance(address, dict):
                continue
            country = str(address.get("land") or "").strip()
            country = "Germany" if country.upper() == "DEUTSCHLAND" else country.title()
            places.append(", ".join(part for part in (str(address.get("ort") or "").strip(), country) if part))
        occupations = [str(value) for value in item.get("alleBerufe") or [] if value]
        published = str(item.get("datumErsteVeroeffentlichung") or (item.get("veroeffentlichungszeitraum") or {}).get("von") or "")
        records.append(_job_record(
            "bundesagentur", reference,
            title=title,
            company=str(item.get("firma") or ""),
            location="; ".join(dict.fromkeys(place for place in places if place)),
            url=BUNDESAGENTUR_JOB_URL + quote(reference, safe=""),
            description=". ".join(dict.fromkeys([str(item.get("hauptberuf") or ""), *occupations])).strip(". "),
            workplace="Home office possible" if item.get("homeofficemoeglich") else "",
            employment="Full-time" if item.get("arbeitszeitVollzeit") else "",
            published=published,
            payload={"referenznummer": reference, "api_source": BUNDESAGENTUR_API_URL},
        ))
    return records


# --- job-room.ch / arbeit.swiss (Switzerland) -------------------------------------------------------------

def jobroom_search_jobs(query: str, *, canton_codes: list[str] | None = None, limit: int = 50) -> list[dict]:
    """Search job-room.ch, the Swiss public employment service (arbeit.swiss), for one phrase.

    `canton_codes` ("ZH", "GE"…) narrows the search; empty searches all of Switzerland. Ads of the last 60 days."""
    body = {
        "workloadPercentageMin": 0, "workloadPercentageMax": 100, "permanent": None, "companyName": None,
        "onlineSince": 60, "displayRestricted": False, "professionCodes": [], "keywords": [_search_text(query, "job-room.ch")],
        "communalCodes": [], "cantonCodes": sorted({code.upper() for code in canton_codes or [] if code}),
    }
    url = f"{JOBROOM_SEARCH_URL}?{urlencode({'page': 0, 'size': max(1, min(int(limit), 100)), 'sort': 'score'})}"
    data = _request_json(url, "job-room.ch (arbeit.swiss)", body=body)
    if not isinstance(data, list):
        raise SourceError("job-room.ch returned an unexpected format.")
    records = []
    for row in data:
        advert = row.get("jobAdvertisement") if isinstance(row, dict) else None
        if not isinstance(advert, dict) or not advert.get("id"):
            continue
        content = advert.get("jobContent") if isinstance(advert.get("jobContent"), dict) else {}
        descriptions = [item for item in content.get("jobDescriptions") or [] if isinstance(item, dict)]
        description = next((item for item in descriptions if item.get("languageIsoCode") == "en"), descriptions[0] if descriptions else {})
        title = html_to_text(str(description.get("title") or ""))
        if not title:
            continue
        listing_url = JOBROOM_JOB_URL + quote(str(advert["id"]), safe="")
        url = _web_link(str(content.get("externalUrl") or "")) or listing_url  # the employer's own posting, when the ad links to one
        location = content.get("location") if isinstance(content.get("location"), dict) else {}
        country = "Switzerland" if str(location.get("countryIsoCode") or "CH").upper() == "CH" else str(location.get("countryIsoCode") or "")
        employment = content.get("employment") if isinstance(content.get("employment"), dict) else {}
        workload = "–".join(dict.fromkeys(str(employment.get(key) or "").strip() for key in ("workloadPercentageMin", "workloadPercentageMax") if employment.get(key)))
        publication = advert.get("publication") if isinstance(advert.get("publication"), dict) else {}
        records.append(_job_record(
            "job-room", str(advert["id"]),
            title=title,
            company=str((content.get("company") or {}).get("name") or "") if isinstance(content.get("company"), dict) else "",
            location=", ".join(part for part in (str(location.get("city") or "").strip(), str(location.get("cantonCode") or "").strip(), country) if part),
            url=url,
            description=html_to_text(str(description.get("description") or ""))[:6000],
            employment=", ".join(part for part in (f"{workload}%" if workload else "", "permanent" if employment.get("permanent") else "") if part),
            published=str(publication.get("startDate") or ""),
            payload={"job_room_id": str(advert["id"]), "listing_url": listing_url, "api_source": JOBROOM_SEARCH_URL},
        ))
    return records


# --- GermanTechJobs and SwissDevJobs (one public job list each, filtered on this computer) ------------------

def _devjobs_list(base_url: str, source: str, country: str, label: str) -> list[dict]:
    cached = _LIST_CACHE.get(base_url)
    if cached and time.monotonic() - cached[0] < LIST_CACHE_SECONDS:
        return [dict(record) for record in cached[1]]
    data = _request_json(f"{base_url}/api/jobsLight", label)
    if not isinstance(data, list):
        raise SourceError(f"{label} returned an unexpected format.")
    workplaces = {"remote": "Remote", "hybrid": "Hybrid", "office": "On-site"}
    records = []
    for job in data:
        if not isinstance(job, dict) or job.get("isPaused"):
            continue
        slug, title = str(job.get("jobUrl") or "").strip(), str(job.get("name") or "").strip()
        if not slug or not title:
            continue
        workplace = workplaces.get(str(job.get("workplace") or "").casefold(), "")
        if workplace == "Remote" and job.get("remoteType"):
            workplace = f"Remote ({job['remoteType']})"
        salary = ""
        if job.get("annualSalaryFrom") and job.get("annualSalaryTo"):
            currency = "CHF" if country == "Switzerland" else "EUR"
            salary = f"Salary {currency} {int(job['annualSalaryFrom']):,}–{int(job['annualSalaryTo']):,} per year"
        technologies = ", ".join(str(item) for item in job.get("technologies") or [] if item)
        details = [str(job.get("expLevel") or ""), str(job.get("jobType") or ""), technologies, salary,
                   f"Language: {job['language']}" if job.get("language") else ""]
        records.append(_job_record(
            source, slug,
            title=title,
            company=str(job.get("company") or ""),
            location=", ".join(part for part in (str(job.get("actualCity") or job.get("cityCategory") or "").strip(), country) if part),
            url=f"{base_url}/jobs/{quote(slug, safe='')}",
            description=" · ".join(part for part in details if part),
            workplace=workplace,
            employment=str(job.get("jobType") or ""),
            published=str(job.get("activeFrom") or ""),
            payload={"job_slug": slug, "api_source": f"{base_url}/api/jobsLight"},
        ))
    _LIST_CACHE[base_url] = (time.monotonic(), records)
    return [dict(record) for record in records]


def germantechjobs_jobs() -> list[dict]:
    """All open jobs on GermanTechJobs (one download, reused for 15 minutes)."""
    return _devjobs_list(GERMANTECHJOBS_URL, "germantechjobs", "Germany", "GermanTechJobs")


def swissdevjobs_jobs() -> list[dict]:
    """All open jobs on SwissDevJobs (one download, reused for 15 minutes)."""
    return _devjobs_list(SWISSDEVJOBS_URL, "swissdevjobs", "Switzerland", "SwissDevJobs")


# --- ICTjobs.ch (Switzerland) -------------------------------------------------------------------------------

def ictjobs_search_jobs(query: str, *, limit: int = 30) -> list[dict]:
    """Search ICTjobs.ch, a Swiss IT job board, for one phrase (its public WordPress search)."""
    params = {"search": _search_text(query, "ICTjobs.ch"), "per_page": max(1, min(int(limit), 50)),
              "_embed": "wp:term", "_fields": "id,date,link,title,_links,_embedded"}
    data = _request_json(f"{ICTJOBS_POSTS_URL}?{urlencode(params)}", "ICTjobs.ch")
    if not isinstance(data, list):
        raise SourceError("ICTjobs.ch returned an unexpected format.")
    records = []
    for post in data:
        if not isinstance(post, dict) or not post.get("id"):
            continue
        title = html_to_text(str((post.get("title") or {}).get("rendered") or "")) if isinstance(post.get("title"), dict) else ""
        url = _web_link(str(post.get("link") or ""))
        if not title or not url:
            continue
        terms: dict[str, list[str]] = {}
        embedded = post.get("_embedded") if isinstance(post.get("_embedded"), dict) else {}
        for group in embedded.get("wp:term") or []:
            for term in group if isinstance(group, list) else []:
                if isinstance(term, dict) and term.get("name"):
                    terms.setdefault(str(term.get("taxonomy") or ""), []).append(html_to_text(str(term["name"])))
        city = (terms.get("ctx_flake_location") or terms.get("ctx_work_location") or [""])[0]
        details = [", ".join(terms.get("post_tag", [])), ", ".join(terms.get("ctx_prof_group", [])),
                   ", ".join(terms.get("ctx_workload", [])), ", ".join(terms.get("ctx_work_location", []))]
        records.append(_job_record(
            "ictjobs", str(post["id"]),
            title=title,
            company="",
            location=", ".join(part for part in (city, "Switzerland") if part),
            url=url,
            description=" · ".join(part for part in details if part),
            employment=", ".join(terms.get("ctx_employment_type", [])),
            published=str(post.get("date") or ""),
            payload={"post_id": str(post["id"]), "api_source": ICTJOBS_POSTS_URL},
        ))
    return records


# --- How Discover uses them -----------------------------------------------------------------------------------

def _places_in(country_code: str, selected_places: list[dict], remote_places: list[dict]) -> tuple[list[dict], bool]:
    """The selected places a country's source should search, and whether the whole country is wanted.

    Places typed by hand (kind "custom") have no country, so every source tries them."""
    places = [place for place in selected_places
              if str(place.get("country_code") or "").upper() == country_code or place.get("kind") == "custom"]
    whole_country = any(str(place.get("country_code") or "").upper() == country_code
                        and place.get("kind") == "country" for place in [*selected_places, *remote_places])
    return [place for place in places if place.get("kind") != "country"], whole_country


def _wanted(country_code: str, selected_places: list[dict], remote_places: list[dict]) -> bool:
    if not selected_places and not remote_places:
        return True  # no place chosen: search the whole country and let Discover's filter decide
    places, whole_country = _places_in(country_code, selected_places, remote_places)
    return bool(places) or whole_country


def bundesagentur_scan(term: str, *, selected_places: list[dict], radius_by_id: dict[str, int],
                       remote_places: list[dict], location_filter: str = "") -> list[dict]:
    """One phrase on the Bundesagentur: once per German place (with its radius), or once for all of Germany."""
    if not _wanted("DE", selected_places, remote_places):
        return []
    places, whole_country = _places_in("DE", selected_places, remote_places)
    if not selected_places and not remote_places and location_filter.strip():
        return bundesagentur_search_jobs(term, where=location_filter)
    if whole_country or not places:
        return bundesagentur_search_jobs(term)
    records: list[dict] = []
    for place in places:
        radius = int(radius_by_id.get(str(place.get("id") or ""), 0) or 0)
        records += _bundesagentur_at_place(term, place, radius)
    return records


def _german_names_first(place: dict) -> list[str]:
    """The place's names, German-looking ones first: the list stores "Munich" as the name and "München" as an alias."""
    names = list(dict.fromkeys(str(value).strip() for value in [place.get("name"), *(place.get("aliases") or [])] if str(value or "").strip()))
    return sorted(names, key=lambda name: (not any(letter in name for letter in "äöüßÄÖÜ"), names.index(name)))


def _bundesagentur_at_place(term: str, place: dict, radius_km: int) -> list[dict]:
    place_id = str(place.get("id") or place.get("name") or "")
    known = _BUNDESAGENTUR_PLACE_NAMES.get(place_id)
    for name in ([known] if known else _german_names_first(place)[:4]):
        try:
            records = bundesagentur_search_jobs(term, where=name, radius_km=radius_km)
        except UnknownPlace:
            continue
        _BUNDESAGENTUR_PLACE_NAMES[place_id] = name
        return records
    raise SourceError(f"The Bundesagentur für Arbeit did not recognise {place.get('name') or 'this place'}. "
                      "Add the place again with its German name (for example München or Bayern).")


def jobroom_scan(term: str, *, selected_places: list[dict], radius_by_id: dict[str, int],
                 remote_places: list[dict], location_filter: str = "") -> list[dict]:
    """One phrase on job-room.ch, narrowed to the cantons of the selected Swiss places."""
    if not _wanted("CH", selected_places, remote_places):
        return []
    places, whole_country = _places_in("CH", selected_places, remote_places)
    cantons = [] if whole_country or any(place.get("kind") == "custom" for place in places) else sorted({
        str(place.get("region_code") or "").split(".")[-1] for place in places
        if str(place.get("region_code") or "").startswith("CH.")})
    return jobroom_search_jobs(term, canton_codes=cantons)


def ictjobs_scan(term: str, *, selected_places: list[dict], radius_by_id: dict[str, int],
                 remote_places: list[dict], location_filter: str = "") -> list[dict]:
    """One phrase on ICTjobs.ch (all of Switzerland); Discover's place filter keeps the right ones."""
    return ictjobs_search_jobs(term) if _wanted("CH", selected_places, remote_places) else []


@dataclass(frozen=True)
class PublicSource:
    label: str        # the name Discover shows and saves with a search
    key: str          # the checkbox key in Discover
    area: str         # the group it is listed under
    help: str         # what it is, in one line
    phrase_limit: int | None = None   # per-phrase sources: phrases per scan (None: no limit)
    search: Callable[..., list[dict]] | None = None   # one phrase → records
    fetch_all: Callable[[], list[dict]] | None = None  # the whole public list → records


PUBLIC_SOURCES: tuple[PublicSource, ...] = (
    PublicSource("Bundesagentur für Arbeit (Germany)", "scan_source_bundesagentur", "Germany",
                 "Germany's official job board, all sectors. Searches each German place you chose, with its radius.",
                 phrase_limit=25, search=bundesagentur_scan),
    PublicSource("GermanTechJobs (Germany)", "scan_source_germantechjobs", "Germany",
                 "German tech jobs, always with a salary. The whole public list is downloaded once and filtered on your computer.",
                 fetch_all=germantechjobs_jobs),
    PublicSource("job-room.ch · arbeit.swiss (Switzerland)", "scan_source_jobroom", "Switzerland",
                 "The Swiss public employment service (RAV), all sectors. Searches the cantons of the Swiss places you chose.",
                 phrase_limit=12, search=jobroom_scan),
    PublicSource("SwissDevJobs (Switzerland)", "scan_source_swissdevjobs", "Switzerland",
                 "Swiss tech jobs, always with a salary. The whole public list is downloaded once and filtered on your computer.",
                 fetch_all=swissdevjobs_jobs),
    PublicSource("ICTjobs.ch (Switzerland)", "scan_source_ictjobs", "Switzerland",
                 "Swiss IT jobs. Searches the whole site for each phrase.",
                 phrase_limit=12, search=ictjobs_scan),
)
