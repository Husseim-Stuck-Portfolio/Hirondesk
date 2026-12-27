"""More public job sources (Europe and remote boards): reading their answers and how Discover uses them.

Every answer below is made up; nothing is sent over the network."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from application_autopilot import discovery_scan, public_job_apis as apis  # noqa: E402
from application_autopilot.sources import SourceError  # noqa: E402

LUXEMBOURG = {"id": "country:LU", "kind": "country", "name": "Luxembourg", "country_code": "LU", "aliases": ["Luxembourg", "Luxemburg"]}
ZURICH = {"id": "city:2", "kind": "city", "name": "Zurich", "country": "Switzerland", "country_code": "CH", "region_code": "CH.ZH", "aliases": ["Zurich", "Zürich"]}
BERLIN = {"id": "city:4", "kind": "city", "name": "Berlin", "country": "Germany", "country_code": "DE", "aliases": ["Berlin"]}
NEW_YORK = {"id": "city:5", "kind": "city", "name": "New York", "country": "United States", "country_code": "US", "aliases": ["New York"]}

EURES_ANSWER = {"numberRecords": 1, "jvs": [{
    "id": "QUJDMTIz", "title": "Analyste de données (H/F)", "description": "<p>Analyse de données</p>", "creationDate": 1796000000000,
    "locationMap": {"LU": [None]}, "employer": {"name": "Non renseigné"},
    "translations": {"fr": {"title": "Analyste de données (H/F)", "description": "Analyse"}, "en": {"title": "Data Analyst (m/f)", "description": "<p>Data analysis for a bank</p>"}},
}]}
HIMALAYAS_ANSWER = {"totalCount": 1, "jobs": [{
    "title": "Data Analyst", "excerpt": "Analyse product data.", "companyName": "Example Remote Ltd", "employmentType": "Full Time",
    "minSalary": 60000, "maxSalary": 80000, "currency": "EUR", "seniority": ["Mid-level"], "categories": ["Data-Analyst"],
    "locationRestrictions": ["Germany", "Luxembourg"], "pubDate": 1796000000,
    "applicationLink": "https://himalayas.app/companies/example/jobs/data-analyst?utm_source=api", "guid": "https://himalayas.app/companies/example/jobs/data-analyst",
}]}
JOBICY_JOB = {"id": 7, "url": "https://jobicy.com/jobs/7-data-analyst", "jobTitle": "Data Analyst", "companyName": "Example Co",
              "jobIndustry": ["Data Science"], "jobType": ["Full-Time"], "jobGeo": "Europe,  Israel", "jobLevel": "Midweight",
              "jobExcerpt": "Remote data work", "pubDate": "2026-12-20T10:00:00+00:00"}
WORKABLE_ANSWER = {"totalSize": 1, "jobs": [{
    "id": "w-1", "title": "Data Analyst", "description": "<p>Join us</p>", "employmentType": "Full-time",
    "url": "https://jobs.workable.com/view/example", "locations": ["Zürich, Zurich, Switzerland"], "location": {"city": "Zürich", "countryName": "Switzerland"},
    "created": "2026-12-01T10:00:00Z", "company": {"title": "Beispiel AG"}, "workplace": "hybrid",
}]}
REMOTEOK_ANSWER = [
    {"last_updated": 1796000000, "legal": "API Terms of Service: please link back to Remote OK."},
    {"id": "1", "position": "Data Analyst", "company": "Example Remote", "location": "", "tags": ["analyst"], "salary_min": 80000,
     "salary_max": 100000, "url": "https://remoteok.com/remote-jobs/1", "date": "2026-12-10T08:00:53+00:00", "description": "<p>Remote</p>"},
]
WORKING_NOMADS_ANSWER = [{"url": "https://www.workingnomads.com/job/go/1/", "title": "Data Engineer", "company_name": "Example Nomads",
                          "category_name": "Development", "tags": "data,python", "location": "Europe", "pub_date": "2026-12-21T14:42:35-05:00",
                          "description": "<p>Data pipelines</p>"}]
JOBTECH_ANSWER = {"total": {"value": 1}, "hits": [{
    "id": "31", "headline": "Data Analyst", "webpage_url": "https://arbetsformedlingen.se/platsbanken/annonser/31",
    "employer": {"name": "Exempel AB"}, "workplace_address": {"municipality": "Exempelstad", "country": "Sverige"},
    "description": {"text": "Vi söker en dataanalytiker."}, "employment_type": {"label": "Vanlig anställning"},
    "workplace_model": {"label": "Hybrid"}, "publication_date": "2026-12-22T13:46:00",
}]}


class FakeRequests:
    def __init__(self, missing_jobicy_geos=()):
        self.calls: list[dict] = []
        self.missing_jobicy_geos = set(missing_jobicy_geos)

    def __call__(self, url, label, *, body=None, headers=None):
        parts = urlsplit(url)
        query = {key: values[0] for key, values in parse_qs(parts.query).items()}
        self.calls.append({"host": parts.hostname, "query": query, "body": body})
        if parts.hostname == "europa.eu":
            return EURES_ANSWER
        if parts.hostname == "himalayas.app":
            return HIMALAYAS_ANSWER
        if parts.hostname == "jobicy.com":
            if query.get("geo") in self.missing_jobicy_geos:
                raise SourceError("Jobicy returned HTTP 400.")
            return {"jobs": [dict(JOBICY_JOB, id=f"{query.get('geo')}-7") if query.get("geo") == "luxembourg" else JOBICY_JOB]}
        if parts.hostname == "jobs.workable.com":
            return WORKABLE_ANSWER
        if parts.hostname == "remoteok.com":
            return REMOTEOK_ANSWER
        if parts.hostname == "www.workingnomads.com":
            return WORKING_NOMADS_ANSWER
        if parts.hostname == "jobsearch.api.jobtechdev.se":
            return JOBTECH_ANSWER
        raise AssertionError(f"unexpected request to {url}")


class EuropeRemoteSourceTests(unittest.TestCase):
    def setUp(self):
        apis._LIST_CACHE.clear()
        apis._EURES_LAST_REQUEST[0] = 0.0
        self.waits: list[float] = []
        sleeping = mock.patch.object(apis, "_sleep", self.waits.append)
        sleeping.start()
        self.addCleanup(sleeping.stop)

    def test_eures_waits_10_seconds_between_requests(self):
        clock = [1000.0]
        with mock.patch.object(apis, "_request_json", FakeRequests()), mock.patch.object(apis.time, "monotonic", lambda: clock[0]):
            apis.eures_search_jobs("Data Analyst", country_codes=["LU"])
            clock[0] += 3
            apis.eures_search_jobs("BI Analyst", country_codes=["LU"])
            clock[0] += 20
            apis.eures_search_jobs("Data Engineer", country_codes=["LU"])
        # europa.eu's robots.txt asks every visitor for 10 seconds between requests.
        self.assertEqual(self.waits, [7.0])

    def test_eures_searches_the_chosen_countries_and_prefers_english(self):
        fake = FakeRequests()
        with mock.patch.object(apis, "_request_json", fake):
            records = apis.eures_scan("Data Analyst", selected_places=[LUXEMBOURG, ZURICH, NEW_YORK], radius_by_id={}, remote_places=[])
            skipped = apis.eures_scan("Data Analyst", selected_places=[NEW_YORK], radius_by_id={}, remote_places=[])
        self.assertEqual(fake.calls[0]["body"]["locationCodes"], ["ch", "lu"])  # New York is not a EURES country
        # EURES answers HTTP 400 (RESOURCE_UNAVAILABLE) to best-match sorting with 50 per page; 25 works.
        self.assertEqual((fake.calls[0]["body"]["sortSearch"], fake.calls[0]["body"]["resultsPerPage"]), ("BEST_MATCH", 25))
        self.assertEqual(len(fake.calls), 1)
        self.assertEqual(skipped, [])
        record = records[0]
        self.assertEqual(record["title"], "Data Analyst (m/f)")
        self.assertEqual(record["company"], "Employer not listed")  # "Non renseigné" means not given
        self.assertEqual(record["location"], "Luxembourg")
        self.assertEqual(record["url"], "https://europa.eu/eures/portal/jv-se/jv-details/QUJDMTIz?lang=en")
        self.assertEqual(record["published_at"], "2026-11-30T00:53:20Z")

    def test_himalayas_asks_per_country_or_for_worldwide_jobs(self):
        fake = FakeRequests()
        with mock.patch.object(apis, "_request_json", fake):
            records = apis.himalayas_scan("Data Analyst", selected_places=[BERLIN], radius_by_id={}, remote_places=[LUXEMBOURG])
            apis.himalayas_scan("Data Analyst", selected_places=[], radius_by_id={}, remote_places=[])
        self.assertEqual([call["query"].get("country") for call in fake.calls], ["DE", "LU", None])
        self.assertEqual(fake.calls[2]["query"]["worldwide"], "true")
        record = records[0]
        self.assertEqual(record["url"], "https://himalayas.app/companies/example/jobs/data-analyst?utm_source=api")  # kept unchanged
        self.assertEqual(record["location"], "Remote · Germany, Luxembourg")
        self.assertIn("Salary EUR 60,000–80,000", record["description_text"])

    def test_jobicy_reads_europe_and_country_lists_once_an_hour(self):
        fake = FakeRequests(missing_jobicy_geos={"luxembourg"})
        with mock.patch.object(apis, "_request_json", fake):
            first = apis.jobicy_jobs(selected_places=[BERLIN], remote_places=[LUXEMBOURG], region="country")
            again = apis.jobicy_jobs(selected_places=[BERLIN], remote_places=[LUXEMBOURG], region="country")
            anywhere = apis.jobicy_jobs(selected_places=[], remote_places=[], region="worldwide_remote")
        self.assertEqual([call["query"]["geo"] for call in fake.calls], ["europe", "germany", "luxembourg", "anywhere"])
        self.assertEqual(len(first), 1)  # the same job in two lists counts once
        self.assertEqual(first, again)
        self.assertEqual(first[0]["location"], "Remote · Europe, Israel")
        self.assertEqual(len(anywhere), 1)

    def test_workable_searches_near_each_place(self):
        fake = FakeRequests()
        with mock.patch.object(apis, "_request_json", fake):
            records = apis.workable_scan("Data Analyst", selected_places=[ZURICH, LUXEMBOURG], radius_by_id={}, remote_places=[])
        self.assertEqual([call["query"]["location"] for call in fake.calls], ["Zurich, Switzerland", "Luxembourg"])
        self.assertEqual(records[0]["company"], "Beispiel AG")
        self.assertEqual(records[0]["workplace_type"], "Hybrid")
        self.assertEqual(records[0]["location"], "Zürich, Zurich, Switzerland")

    def test_remote_lists_skip_notices_and_are_reused(self):
        fake = FakeRequests()
        with mock.patch.object(apis, "_request_json", fake):
            remoteok = apis.remoteok_jobs()
            apis.remoteok_jobs()
            nomads = apis.working_nomads_jobs()
        self.assertEqual([call["host"] for call in fake.calls], ["remoteok.com", "www.workingnomads.com"])
        self.assertEqual([record["title"] for record in remoteok], ["Data Analyst"])  # the terms notice is not a job
        self.assertEqual(remoteok[0]["url"], "https://remoteok.com/remote-jobs/1")
        self.assertEqual(remoteok[0]["location"], "Remote · location not stated")
        self.assertEqual(nomads[0]["location"], "Remote · Europe")
        self.assertIn("data, python", nomads[0]["description_text"])

    def test_jobtech_runs_only_for_sweden_or_no_place(self):
        fake = FakeRequests()
        sweden = {"id": "country:SE", "kind": "country", "name": "Sweden", "country_code": "SE"}
        with mock.patch.object(apis, "_request_json", fake):
            self.assertEqual(apis.jobtech_scan("Data Analyst", selected_places=[BERLIN], radius_by_id={}, remote_places=[]), [])
            records = apis.jobtech_scan("Data Analyst", selected_places=[sweden], radius_by_id={}, remote_places=[])
        self.assertEqual(len(fake.calls), 1)
        self.assertEqual(records[0]["location"], "Exempelstad, Sweden")
        self.assertEqual(records[0]["company"], "Exempel AB")
        self.assertEqual(records[0]["workplace_type"], "Hybrid")

    def test_discover_scan_with_every_new_source(self):
        fake = FakeRequests()
        labels = {source.label for source in apis.PUBLIC_SOURCES[5:]}
        with mock.patch.object(apis, "_request_json", fake), mock.patch.object(discovery_scan, "_record_matches_search", lambda *a, **k: True):
            results, failures = discovery_scan.scan_sources(["Data Analyst", "BI Analyst"], "country", labels, [], [], selected_places=[LUXEMBOURG])
        self.assertEqual(failures, [])
        self.assertEqual({record["source"] for record in results}, {"eures", "workable", "himalayas", "jobicy", "remoteok", "workingnomads"})  # JobTech: no Swedish place
        hosts = [call["host"] for call in fake.calls]
        self.assertEqual(hosts.count("remoteok.com") + hosts.count("www.workingnomads.com"), 2)  # one list each for both phrases
        self.assertEqual(len(apis.PUBLIC_SOURCES), 12)


if __name__ == "__main__":
    unittest.main()
