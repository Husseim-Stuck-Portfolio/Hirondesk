"""More public job sources for Discover jobs: read-only searches in Germany, Switzerland, Europe and remote boards. No Streamlit here.

Each source returns job records in the shape `public_job_feed` returns (title, company, location, url,
description_text…), so Discover filters, merges and saves them like its other sources. Nothing is sent
until the user ticks a source and runs a scan; NETWORK_BEHAVIOR.md lists what each request contains.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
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
EURES_SEARCH_URL = "https://europa.eu/eures/api/jv-searchengine/public/jv-search/search"
EURES_JOB_URL = "https://europa.eu/eures/portal/jv-se/jv-details/"
HIMALAYAS_SEARCH_URL = "https://himalayas.app/jobs/api/search"
JOBICY_API_URL = "https://jobicy.com/api/v2/remote-jobs"
JOBICY_CACHE_SECONDS = 3600  # Jobicy asks for only a few requests a day
EURES_REQUEST_GAP_SECONDS = 10  # europa.eu's robots.txt asks every visitor for 10 seconds between requests
_EURES_LAST_REQUEST = [0.0]
_sleep = time.sleep
WORKABLE_SEARCH_URL = "https://jobs.workable.com/api/v1/jobs"
REMOTEOK_API_URL = "https://remoteok.com/api"
WORKING_NOMADS_API_URL = "https://www.workingnomads.com/api/exposed_jobs/"
JOBTECH_SEARCH_URL = "https://jobsearch.api.jobtechdev.se/search"
# The countries EURES covers (EU, EEA and Switzerland), by the codes its search takes.
EURES_COUNTRIES = {
    "AT": "Austria", "BE": "Belgium", "BG": "Bulgaria", "CH": "Switzerland", "CY": "Cyprus", "CZ": "Czechia", "DE": "Germany",
    "DK": "Denmark", "EE": "Estonia", "ES": "Spain", "FI": "Finland", "FR": "France", "GR": "Greece", "HR": "Croatia",
    "HU": "Hungary", "IE": "Ireland", "IS": "Iceland", "IT": "Italy", "LI": "Liechtenstein", "LT": "Lithuania",
    "LU": "Luxembourg", "LV": "Latvia", "MT": "Malta", "NL": "Netherlands", "NO": "Norway", "PL": "Poland",
    "PT": "Portugal", "RO": "Romania", "SE": "Sweden", "SI": "Slovenia", "SK": "Slovakia",
}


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


def germantechjobs_jobs(**_scan) -> list[dict]:
    """All open jobs on GermanTechJobs (one download, reused for 15 minutes)."""
    return _devjobs_list(GERMANTECHJOBS_URL, "germantechjobs", "Germany", "GermanTechJobs")


def swissdevjobs_jobs(**_scan) -> list[dict]:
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


# --- EURES (the EU job portal: EU, EEA and Switzerland) ----------------------------------------------------

def _from_epoch(value: object, *, milliseconds: bool = False) -> str:
    try:
        seconds = float(value) / (1000 if milliseconds else 1)
    except (TypeError, ValueError):
        return str(value or "")
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def eures_search_jobs(query: str, *, country_codes: list[str] | None = None, limit: int = 25) -> list[dict]:
    """Search EURES, the EU job portal, for one phrase in these countries (empty: all EURES countries)."""
    body = {
        # Best-match sorting takes at most 25 per page: with 50, EURES answers HTTP 400 (RESOURCE_UNAVAILABLE).
        "resultsPerPage": max(10, min(int(limit), 25)), "page": 1, "sortSearch": "BEST_MATCH",
        "keywords": [{"keyword": _search_text(query, "EURES"), "specificSearchCode": "EVERYWHERE"}],
        "publicationPeriod": None, "occupationUris": [], "skillUris": [], "requiredExperienceCodes": [],
        "positionScheduleCodes": [], "sectorCodes": [], "educationAndQualificationLevelCodes": [],
        "positionOfferingCodes": [], "locationCodes": sorted({code.casefold() for code in country_codes or [] if code.upper() in EURES_COUNTRIES}),
        "euresFlagCodes": [], "otherBenefitsCodes": [], "requiredLanguages": [], "minNumberPost": None, "sessionId": "hirondesk",
    }
    wait = EURES_REQUEST_GAP_SECONDS - (time.monotonic() - _EURES_LAST_REQUEST[0])
    if wait > 0:
        _sleep(wait)
    _EURES_LAST_REQUEST[0] = time.monotonic()
    data = _request_json(EURES_SEARCH_URL, "EURES", body=body)
    if not isinstance(data, dict) or not isinstance(data.get("jvs"), list):
        raise SourceError("EURES returned an unexpected format.")
    records = []
    for vacancy in data["jvs"]:
        if not isinstance(vacancy, dict) or not vacancy.get("id"):
            continue
        translations = vacancy.get("translations") if isinstance(vacancy.get("translations"), dict) else {}
        text = translations.get("en") if isinstance(translations.get("en"), dict) else vacancy
        title = html_to_text(str(text.get("title") or vacancy.get("title") or ""))
        if not title:
            continue
        employer = vacancy.get("employer") if isinstance(vacancy.get("employer"), dict) else {}
        company = str(employer.get("name") or "").strip()
        if company.casefold() in {"non renseigné", "not specified", "nicht angegeben", "n/a"}:
            company = ""
        countries = [EURES_COUNTRIES.get(str(code).upper(), str(code)) for code in (vacancy.get("locationMap") or {})]
        records.append(_job_record(
            "eures", str(vacancy["id"]),
            title=title,
            company=company,
            location=", ".join(countries),
            url=EURES_JOB_URL + quote(str(vacancy["id"]), safe="") + "?lang=en",
            description=html_to_text(str(text.get("description") or vacancy.get("description") or ""))[:6000],
            published=_from_epoch(vacancy.get("creationDate"), milliseconds=True),
            payload={"eures_id": str(vacancy["id"]), "api_source": EURES_SEARCH_URL},
        ))
    return records


# --- Himalayas (remote jobs, filtered by the countries they accept) -------------------------------------------

def himalayas_search_jobs(query: str, *, country: str = "", worldwide: bool = False) -> list[dict]:
    """Search Himalayas remote jobs for one phrase: open to `country` (ISO code), or worldwide-friendly ones only."""
    params: dict[str, object] = {"q": _search_text(query, "Himalayas"), "page": 1}
    if country:
        params["country"] = country.upper()
    if worldwide:
        params["worldwide"] = "true"
    data = _request_json(f"{HIMALAYAS_SEARCH_URL}?{urlencode(params)}", "Himalayas")
    if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
        raise SourceError("Himalayas returned an unexpected format.")
    records = []
    for job in data["jobs"]:
        if not isinstance(job, dict):
            continue
        url = _web_link(str(job.get("applicationLink") or ""))  # Himalayas asks for its own apply link, unchanged
        title = str(job.get("title") or "").strip()
        if not url or not title:
            continue
        places = [str(item) for item in job.get("locationRestrictions") or [] if item]
        location = "Remote, worldwide" if not places else "Remote · " + ", ".join(places[:8]) + (f" +{len(places) - 8} more" if len(places) > 8 else "")
        salary = ""
        if job.get("minSalary") and job.get("maxSalary"):
            salary = f"Salary {job.get('currency') or ''} {int(job['minSalary']):,}–{int(job['maxSalary']):,}".replace("  ", " ")
        details = [str(job.get("excerpt") or ""), ", ".join(str(item) for item in job.get("seniority") or [] if item),
                   ", ".join(str(item) for item in job.get("categories") or [] if item).replace("-", " "), salary]
        records.append(_job_record(
            "himalayas", str(job.get("guid") or url),
            title=title,
            company=str(job.get("companyName") or ""),
            location=location,
            url=url,
            description=" · ".join(part for part in details if part),
            workplace="Remote",
            employment=str(job.get("employmentType") or ""),
            published=_from_epoch(job.get("pubDate")),
            payload={"guid": str(job.get("guid") or ""), "api_source": HIMALAYAS_SEARCH_URL, "attribution_url": "https://himalayas.app/"},
        ))
    return records


# --- Jobicy (remote jobs by region, read as whole lists) --------------------------------------------------------

def jobicy_jobs(*, selected_places: list[dict] | None = None, remote_places: list[dict] | None = None, region: str = "", **_scan) -> list[dict]:
    """Jobicy's latest remote jobs for Europe and each chosen country (Anywhere for remote-from-anywhere), each list cached an hour."""
    names = {str(place.get("name") if place.get("kind") == "country" else place.get("country") or "").strip()
             for place in [*(selected_places or []), *(remote_places or [])]}
    geos = ["anywhere"] if region == "worldwide_remote" and not names - {""} else ["europe"]
    geos += sorted({name.casefold().replace(" ", "-") for name in names if name})
    records: dict[str, dict] = {}
    for geo in geos:
        cache_key = f"{JOBICY_API_URL}?geo={geo}"
        cached = _LIST_CACHE.get(cache_key)
        if cached and time.monotonic() - cached[0] < JOBICY_CACHE_SECONDS:
            jobs = cached[1]
        else:
            try:
                data = _request_json(f"{JOBICY_API_URL}?{urlencode({'count': 100, 'geo': geo})}", "Jobicy")
            except SourceError as exc:
                if geo != geos[0] and "HTTP 400" in str(exc):
                    _LIST_CACHE[cache_key] = (time.monotonic(), [])  # Jobicy has no list for this country; Europe still covers it
                    continue
                raise
            if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
                raise SourceError("Jobicy returned an unexpected format.")
            jobs = []
            for job in data["jobs"]:
                url = _web_link(str(job.get("url") or "")) if isinstance(job, dict) else ""
                if not url or not str(job.get("jobTitle") or "").strip():
                    continue
                salary = ""
                if job.get("annualSalaryMin") and job.get("annualSalaryMax"):
                    salary = f"Salary {job.get('salaryCurrency') or ''} {int(job['annualSalaryMin']):,}–{int(job['annualSalaryMax']):,} per year"
                jobs.append(_job_record(
                    "jobicy", str(job.get("id") or url),
                    title=html_to_text(str(job["jobTitle"])),
                    company=str(job.get("companyName") or ""),
                    location="Remote · " + " ".join(str(job.get("jobGeo") or "").split()),
                    url=url,
                    description=" · ".join(part for part in (html_to_text(str(job.get("jobExcerpt") or "")),
                                                              ", ".join(str(item) for item in job.get("jobIndustry") or [] if item),
                                                              str(job.get("jobLevel") or ""), salary) if part),
                    workplace="Remote",
                    employment=", ".join(str(item) for item in job.get("jobType") or [] if item),
                    published=str(job.get("pubDate") or ""),
                    payload={"jobicy_id": str(job.get("id") or ""), "api_source": JOBICY_API_URL},
                ))
            _LIST_CACHE[cache_key] = (time.monotonic(), jobs)
        for record in jobs:
            records.setdefault(record["source_key"], dict(record))
    return list(records.values())


# --- Workable job search (companies hiring through Workable) ----------------------------------------------------

def _workable_location(place: dict) -> str:
    if place.get("kind") in {"country", "custom"}:
        return str(place.get("name") or "")
    return ", ".join(part for part in (str(place.get("name") or ""), str(place.get("country") or "")) if part)


def workable_search_jobs(query: str, *, location: str = "") -> list[dict]:
    """Search jobs.workable.com for one phrase, near `location` ("Zürich, Switzerland"; empty: everywhere)."""
    params = {"query": _search_text(query, "Workable")}
    if location.strip():
        params["location"] = location.strip()
    data = _request_json(f"{WORKABLE_SEARCH_URL}?{urlencode(params)}", "Workable")
    if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
        raise SourceError("Workable returned an unexpected format.")
    workplaces = {"remote": "Remote", "hybrid": "Hybrid", "on_site": "On-site"}
    records = []
    for job in data["jobs"]:
        if not isinstance(job, dict) or not job.get("id"):
            continue
        url, title = _web_link(str(job.get("url") or "")), str(job.get("title") or "").strip()
        if not url or not title:
            continue
        place = job.get("location") if isinstance(job.get("location"), dict) else {}
        company = job.get("company") if isinstance(job.get("company"), dict) else {}
        records.append(_job_record(
            "workable", str(job["id"]),
            title=title,
            company=str(company.get("title") or ""),
            location="; ".join(str(item) for item in job.get("locations") or [] if item)
                     or ", ".join(str(place.get(key) or "") for key in ("city", "countryName") if place.get(key)),
            url=url,
            description=html_to_text(str(job.get("description") or ""))[:6000],
            workplace=workplaces.get(str(job.get("workplace") or ""), ""),
            employment=str(job.get("employmentType") or ""),
            published=str(job.get("created") or ""),
            payload={"workable_id": str(job["id"]), "api_source": WORKABLE_SEARCH_URL},
        ))
    return records


# --- RemoteOK and Working Nomads (whole lists of recent remote jobs) -----------------------------------------

def _remote_list(url: str, label: str, parse: Callable[[dict], dict | None]) -> list[dict]:
    cached = _LIST_CACHE.get(url)
    if cached and time.monotonic() - cached[0] < LIST_CACHE_SECONDS:
        return [dict(record) for record in cached[1]]
    data = _request_json(url, label)
    if not isinstance(data, list):
        raise SourceError(f"{label} returned an unexpected format.")
    records = [record for record in (parse(item) for item in data if isinstance(item, dict)) if record]
    _LIST_CACHE[url] = (time.monotonic(), records)
    return [dict(record) for record in records]


def _remoteok_record(job: dict) -> dict | None:
    url, title = _web_link(str(job.get("url") or "")), str(job.get("position") or "").strip()
    if not job.get("id") or not url or not title:
        return None  # the first entry is RemoteOK's terms notice
    salary = f"Salary USD {int(job['salary_min']):,}–{int(job['salary_max']):,}" if job.get("salary_min") and job.get("salary_max") else ""
    return _job_record(
        "remoteok", str(job["id"]),
        title=title,
        company=str(job.get("company") or ""),
        location="Remote · " + (str(job.get("location") or "").strip() or "location not stated"),
        url=url,  # RemoteOK asks for a link back to its own listing
        description=" · ".join(part for part in (html_to_text(str(job.get("description") or ""))[:4000],
                                                  ", ".join(str(item) for item in job.get("tags") or [] if item), salary) if part),
        workplace="Remote",
        published=str(job.get("date") or ""),
        payload={"remoteok_id": str(job["id"]), "api_source": REMOTEOK_API_URL, "attribution_url": "https://remoteok.com/"},
    )


def remoteok_jobs(**_scan) -> list[dict]:
    """RemoteOK's latest remote jobs (one download, reused for 15 minutes)."""
    return _remote_list(REMOTEOK_API_URL, "RemoteOK", _remoteok_record)


def _working_nomads_record(job: dict) -> dict | None:
    url, title = _web_link(str(job.get("url") or "")), str(job.get("title") or "").strip()
    if not url or not title:
        return None
    return _job_record(
        "workingnomads", url,
        title=title,
        company=str(job.get("company_name") or ""),
        location="Remote · " + (" ".join(str(job.get("location") or "").split()) or "location not stated"),
        url=url,
        description=" · ".join(part for part in (html_to_text(str(job.get("description") or ""))[:4000],
                                                  str(job.get("category_name") or ""), str(job.get("tags") or "").replace(",", ", ")) if part),
        workplace="Remote",
        published=str(job.get("pub_date") or ""),
        payload={"api_source": WORKING_NOMADS_API_URL},
    )


def working_nomads_jobs(**_scan) -> list[dict]:
    """Working Nomads' latest remote jobs (one download, reused for 15 minutes)."""
    return _remote_list(WORKING_NOMADS_API_URL, "Working Nomads", _working_nomads_record)


# --- JobTech (Sweden's public employment service, open data) -------------------------------------------------

def jobtech_search_jobs(query: str, *, limit: int = 50) -> list[dict]:
    """Search Arbetsförmedlingen's open JobSearch API (Sweden) for one phrase."""
    params = {"q": _search_text(query, "JobTech"), "limit": max(1, min(int(limit), 100))}
    data = _request_json(f"{JOBTECH_SEARCH_URL}?{urlencode(params)}", "JobTech (Arbetsförmedlingen)")
    if not isinstance(data, dict) or not isinstance(data.get("hits"), list):
        raise SourceError("JobTech returned an unexpected format.")
    records = []
    for ad in data["hits"]:
        if not isinstance(ad, dict) or not ad.get("id"):
            continue
        url, title = _web_link(str(ad.get("webpage_url") or "")), str(ad.get("headline") or "").strip()
        if not url or not title:
            continue
        address = ad.get("workplace_address") if isinstance(ad.get("workplace_address"), dict) else {}
        description = ad.get("description") if isinstance(ad.get("description"), dict) else {}
        employment = ad.get("employment_type") if isinstance(ad.get("employment_type"), dict) else {}
        model = ad.get("workplace_model") if isinstance(ad.get("workplace_model"), dict) else {}
        records.append(_job_record(
            "jobtech", str(ad["id"]),
            title=title,
            company=str((ad.get("employer") or {}).get("name") or "") if isinstance(ad.get("employer"), dict) else "",
            location=", ".join(part for part in (str(address.get("municipality") or address.get("city") or "").strip(), "Sweden") if part),
            url=url,
            description=str(description.get("text") or "")[:6000],
            workplace=str(model.get("label") or ""),
            employment=str(employment.get("label") or ""),
            published=str(ad.get("publication_date") or ""),
            payload={"jobtech_id": str(ad["id"]), "api_source": JOBTECH_SEARCH_URL},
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


def _country_codes(selected_places: list[dict], remote_places: list[dict]) -> list[str]:
    return sorted({str(place.get("country_code") or "").upper() for place in [*selected_places, *remote_places] if place.get("country_code")})


def eures_scan(term: str, *, selected_places: list[dict], radius_by_id: dict[str, int],
               remote_places: list[dict], location_filter: str = "") -> list[dict]:
    """One phrase on EURES, in the chosen countries (all EURES countries when none is chosen)."""
    codes = _country_codes(selected_places, remote_places)
    wanted = [code for code in codes if code in EURES_COUNTRIES]
    if codes and not wanted and not any(place.get("kind") == "custom" for place in selected_places):
        return []
    return eures_search_jobs(term, country_codes=wanted)


def himalayas_scan(term: str, *, selected_places: list[dict], radius_by_id: dict[str, int],
                   remote_places: list[dict], location_filter: str = "") -> list[dict]:
    """One phrase on Himalayas: once per chosen country (at most 3), or worldwide-friendly jobs only."""
    codes = _country_codes(selected_places, remote_places)[:3]
    if not codes:
        return himalayas_search_jobs(term, worldwide=True)
    records: list[dict] = []
    for code in codes:
        records += himalayas_search_jobs(term, country=code)
    return records


def workable_scan(term: str, *, selected_places: list[dict], radius_by_id: dict[str, int],
                  remote_places: list[dict], location_filter: str = "") -> list[dict]:
    """One phrase on Workable, near each chosen place (at most 3), or everywhere."""
    locations = list(dict.fromkeys(_workable_location(place) for place in [*selected_places, *remote_places]))[:3]
    if not locations:
        return workable_search_jobs(term)
    records: list[dict] = []
    for location in locations:
        records += workable_search_jobs(term, location=location)
    return records


def jobtech_scan(term: str, *, selected_places: list[dict], radius_by_id: dict[str, int],
                 remote_places: list[dict], location_filter: str = "") -> list[dict]:
    """One phrase on JobTech, when Sweden (or no place) is chosen."""
    return jobtech_search_jobs(term) if _wanted("SE", selected_places, remote_places) else []


@dataclass(frozen=True)
class PublicSource:
    label: str        # the name Discover shows and saves with a search
    key: str          # the checkbox key in Discover
    area: str         # the group it is listed under
    help: str         # what it is, in one line
    phrase_limit: int | None = None   # per-phrase sources: phrases per scan (None: no limit)
    search: Callable[..., list[dict]] | None = None   # one phrase → records
    fetch_all: Callable[..., list[dict]] | None = None  # the whole public list → records (gets the scan's places)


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
    PublicSource("EURES (Europe)", "scan_source_eures", "Europe",
                 "The EU job portal: public employment services of the EU, EEA and Switzerland, Luxembourg included. "
                 "Searches the countries you chose, one phrase every 10 seconds as the portal asks.",
                 phrase_limit=12, search=eures_scan),
    PublicSource("Workable job search (Europe)", "scan_source_workable", "Europe",
                 "Jobs of companies that hire through Workable. Searches near the places you chose (up to 3).",
                 phrase_limit=10, search=workable_scan),
    PublicSource("JobTech · Arbetsförmedlingen (Sweden)", "scan_source_jobtech", "Europe",
                 "Sweden's public employment service (open data). Searched only when Sweden is one of your places, or no place is chosen.",
                 phrase_limit=25, search=jobtech_scan),
    PublicSource("Himalayas (remote)", "scan_source_himalayas", "Remote",
                 "Remote jobs open to the countries you chose (up to 3), or to anyone. Links go to Himalayas, as it asks.",
                 phrase_limit=10, search=himalayas_scan),
    PublicSource("Jobicy (remote)", "scan_source_jobicy", "Remote",
                 "Latest remote jobs for Europe and your countries. Read as whole lists, at most once an hour, as Jobicy asks.",
                 fetch_all=jobicy_jobs),
    PublicSource("RemoteOK (remote)", "scan_source_remoteok", "Remote",
                 "Latest remote jobs worldwide. One list, filtered on your computer; links go to RemoteOK, as it asks.",
                 fetch_all=remoteok_jobs),
    PublicSource("Working Nomads (remote)", "scan_source_workingnomads", "Remote",
                 "Latest remote jobs worldwide. One list, filtered on your computer.",
                 fetch_all=working_nomads_jobs),
)
