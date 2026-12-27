"""More public job sources (Germany and Switzerland): reading their answers and how Discover uses them.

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

MUNICH = {"id": "city:1", "kind": "city", "name": "Munich", "country_code": "DE", "region_code": "DE.02", "aliases": ["Munich", "Muenchen", "München"]}
BAVARIA = {"id": "region:DE.02", "kind": "region", "name": "Bavaria", "country_code": "DE", "region_code": "DE.02",
           "aliases": ["Bavaria", "Free State of Bavaria", "Bayern"]}
ZURICH = {"id": "city:2", "kind": "city", "name": "Zurich", "country_code": "CH", "region_code": "CH.ZH", "aliases": ["Zurich", "Zürich"]}
GENEVA = {"id": "city:3", "kind": "city", "name": "Geneva", "country_code": "CH", "region_code": "CH.GE", "aliases": ["Geneva", "Genève"]}
SWITZERLAND = {"id": "country:CH", "kind": "country", "name": "Switzerland", "country_code": "CH", "aliases": ["Switzerland", "Schweiz"]}


def ba_answer(where: str = "", valid: bool = True) -> dict:
    return {
        "maxErgebnisse": 1,
        "woOutput": {"suchmodus": "UMKREISSUCHE" if valid else "UNGUELTIG", "bereinigterOrt": where} if where else {},
        "ergebnisliste": [] if not valid else [{
            "referenznummer": "10000-0000000001-S",
            "stellenangebotsTitel": "Data Analyst (m/w/d)",
            "firma": "Beispiel GmbH",
            "hauptberuf": "Data Analyst/in",
            "alleBerufe": ["Data Analyst/in", "Business Intelligence"],
            "stellenlokationen": [{"adresse": {"plz": "00000", "ort": "Musterstadt", "region": "BAYERN", "land": "DEUTSCHLAND"}}],
            "homeofficemoeglich": True,
            "arbeitszeitVollzeit": True,
            "datumErsteVeroeffentlichung": "2026-12-01",
        }],
    }


JOBROOM_ANSWER = [{"jobAdvertisement": {
    "id": "00000000-0000-0000-0000-000000000001",
    "publication": {"startDate": "2026-12-19"},
    "jobContent": {
        "externalUrl": "https://careers.example.ch/jobs/1",
        "jobDescriptions": [{"languageIsoCode": "de", "title": "<em>Data</em> <em>Analyst</em> | Beispiel AG", "description": "Wir suchen <em>Data</em> Analysten."}],
        "company": {"name": "Beispiel AG"},
        "employment": {"permanent": True, "workloadPercentageMin": "80", "workloadPercentageMax": "100"},
        "location": {"city": "Musterdorf", "cantonCode": "ZH", "countryIsoCode": "CH"},
    },
}}]

DEVJOBS_ANSWER = [
    {"jobUrl": "Beispiel-AG-Data-Engineer", "name": "Data Engineer", "company": "Beispiel AG", "actualCity": "Musterdorf",
     "workplace": "hybrid", "expLevel": "Senior", "jobType": "Full-Time", "technologies": ["Python", "SQL"],
     "annualSalaryFrom": 100000, "annualSalaryTo": 120000, "language": "English", "activeFrom": "2026-12-20T00:00:00.000+01:00"},
    {"jobUrl": "Remote-AG-Data-Analyst", "name": "Data Analyst", "company": "Remote AG", "actualCity": "Musterdorf",
     "workplace": "remote", "remoteType": "anywhere"},
    {"jobUrl": "Paused-AG-Developer", "name": "Developer", "company": "Paused AG", "isPaused": True},
]

ICTJOBS_ANSWER = [{
    "id": 101, "date": "2026-12-18T15:58:00", "link": "https://ictjobs.ch/beratung/business-analyst-80-100/",
    "title": {"rendered": "Business Analyst/in 80&#8211;100%"},
    "_embedded": {"wp:term": [
        [{"taxonomy": "post_tag", "name": "Business Analyst"}, {"taxonomy": "post_tag", "name": "Data Analyst"}],
        [{"taxonomy": "ctx_employment_type", "name": "Voll-/Teilzeitstelle"}, {"taxonomy": "ctx_workload", "name": "80-100%"},
         {"taxonomy": "ctx_work_location", "name": "Grossraum Zürich"}, {"taxonomy": "ctx_flake_location", "name": "Zürich"}],
    ]},
}]


class FakeRequests:
    """Stands in for _request_json: answers by address and records every request."""

    def __init__(self, ba_valid_places=None):
        self.calls: list[dict] = []
        self.ba_valid_places = ba_valid_places

    def __call__(self, url, label, *, body=None, headers=None):
        parts = urlsplit(url)
        query = {key: values[0] for key, values in parse_qs(parts.query).items()}
        self.calls.append({"host": parts.hostname, "path": parts.path, "query": query, "body": body, "headers": headers or {}})
        if parts.hostname == "rest.arbeitsagentur.de":
            where = query.get("wo", "")
            return ba_answer(where, valid=not where or self.ba_valid_places is None or where in self.ba_valid_places)
        if parts.hostname == "www.job-room.ch":
            return JOBROOM_ANSWER
        if parts.path == "/api/jobsLight":
            return DEVJOBS_ANSWER
        if parts.hostname == "ictjobs.ch":
            return ICTJOBS_ANSWER
        raise AssertionError(f"unexpected request to {url}")


class PublicJobApiTests(unittest.TestCase):
    def setUp(self):
        apis._LIST_CACHE.clear()
        apis._BUNDESAGENTUR_PLACE_NAMES.clear()

    def test_bundesagentur_result_becomes_a_job_record(self):
        fake = FakeRequests()
        with mock.patch.object(apis, "_request_json", fake):
            records = apis.bundesagentur_search_jobs("Data Analyst", where="München", radius_km=25)
        call = fake.calls[0]
        self.assertEqual(call["headers"], {"X-API-Key": "jobboerse-jobsuche"})
        self.assertEqual(call["query"], {"was": "Data Analyst", "angebotsart": "1", "page": "1", "size": "50", "wo": "München", "umkreis": "25"})
        record = records[0]
        self.assertEqual(record["source"], "bundesagentur")
        self.assertEqual(record["url"], "https://www.arbeitsagentur.de/jobsuche/jobdetail/10000-0000000001-S")
        self.assertEqual(record["location"], "Musterstadt, Germany")
        self.assertEqual(record["company"], "Beispiel GmbH")
        self.assertEqual(record["workplace_type"], "Home office possible")
        self.assertIn("Business Intelligence", record["description_text"])

    def test_bundesagentur_uses_the_german_name_of_a_place_and_remembers_it(self):
        fake = FakeRequests(ba_valid_places={"München", "Bayern"})
        with mock.patch.object(apis, "_request_json", fake):
            apis.bundesagentur_scan("Data Analyst", selected_places=[MUNICH], radius_by_id={"city:1": 30}, remote_places=[])
            apis.bundesagentur_scan("Data Analyst", selected_places=[BAVARIA], radius_by_id={}, remote_places=[])
            apis.bundesagentur_scan("BI Analyst", selected_places=[BAVARIA], radius_by_id={}, remote_places=[])
        places_tried = [call["query"].get("wo") for call in fake.calls]
        # München has an umlaut, so it is tried first; Bayern is found on the third try, then reused.
        self.assertEqual(places_tried, ["München", "Bavaria", "Free State of Bavaria", "Bayern", "Bayern"])
        self.assertEqual(fake.calls[0]["query"]["umkreis"], "30")

    def test_bundesagentur_says_when_it_does_not_know_a_place(self):
        with mock.patch.object(apis, "_request_json", FakeRequests(ba_valid_places=set())):
            with self.assertRaisesRegex(SourceError, "German name"):
                apis.bundesagentur_scan("Data Analyst", selected_places=[MUNICH], radius_by_id={}, remote_places=[])

    def test_country_sources_skip_places_in_other_countries(self):
        fake = FakeRequests()
        with mock.patch.object(apis, "_request_json", fake):
            self.assertEqual(apis.bundesagentur_scan("Data Analyst", selected_places=[ZURICH], radius_by_id={}, remote_places=[]), [])
            self.assertEqual(apis.jobroom_scan("Data Analyst", selected_places=[MUNICH], radius_by_id={}, remote_places=[]), [])
            self.assertEqual(apis.ictjobs_scan("Data Analyst", selected_places=[MUNICH], radius_by_id={}, remote_places=[]), [])
        self.assertEqual(fake.calls, [])

    def test_jobroom_searches_the_cantons_of_swiss_places(self):
        fake = FakeRequests()
        with mock.patch.object(apis, "_request_json", fake):
            records = apis.jobroom_scan("Data Analyst", selected_places=[ZURICH, GENEVA, MUNICH], radius_by_id={}, remote_places=[])
            apis.jobroom_scan("Data Analyst", selected_places=[], radius_by_id={}, remote_places=[SWITZERLAND])
        self.assertEqual(fake.calls[0]["body"]["cantonCodes"], ["GE", "ZH"])
        self.assertEqual(fake.calls[0]["body"]["keywords"], ["Data Analyst"])
        self.assertEqual(fake.calls[1]["body"]["cantonCodes"], [])  # remote anywhere in Switzerland
        record = records[0]
        self.assertEqual(record["title"], "Data Analyst | Beispiel AG")  # search highlights removed
        self.assertEqual(record["url"], "https://careers.example.ch/jobs/1")  # the employer's own posting
        self.assertEqual(record["source_payload"]["listing_url"], "https://www.job-room.ch/job-search/00000000-0000-0000-0000-000000000001")
        self.assertEqual(record["location"], "Musterdorf, ZH, Switzerland")
        self.assertEqual(record["employment_type"], "80–100%, permanent")

    def test_devjobs_list_is_downloaded_once_and_reused(self):
        fake = FakeRequests()
        with mock.patch.object(apis, "_request_json", fake):
            first = apis.swissdevjobs_jobs()
            second = apis.swissdevjobs_jobs()
        self.assertEqual(len(fake.calls), 1)
        self.assertEqual([record["title"] for record in first], ["Data Engineer", "Data Analyst"])  # the paused job is left out
        self.assertEqual(first, second)
        self.assertEqual(first[0]["url"], "https://swissdevjobs.ch/jobs/Beispiel-AG-Data-Engineer")
        self.assertIn("Salary CHF 100,000–120,000 per year", first[0]["description_text"])
        self.assertEqual(first[1]["workplace_type"], "Remote (anywhere)")
        first[0]["title"] = "changed"
        self.assertEqual(apis.swissdevjobs_jobs()[0]["title"], "Data Engineer")  # callers get copies

    def test_ictjobs_post_becomes_a_job_record(self):
        fake = FakeRequests()
        with mock.patch.object(apis, "_request_json", fake):
            records = apis.ictjobs_search_jobs("Data Analyst")
        self.assertEqual(fake.calls[0]["query"]["search"], "Data Analyst")
        record = records[0]
        self.assertEqual(record["title"], "Business Analyst/in 80–100%")
        self.assertEqual(record["location"], "Zürich, Switzerland")
        self.assertEqual(record["company"], "Employer not listed")
        self.assertIn("Data Analyst", record["description_text"])

    def test_discover_scan_searches_the_ticked_sources(self):
        fake = FakeRequests()
        sources = {source.label for source in apis.PUBLIC_SOURCES[:5]}  # the Germany and Switzerland sources
        terms = [f"Data Analyst {index}" for index in range(14)]
        with mock.patch.object(apis, "_request_json", fake), mock.patch.object(discovery_scan, "_record_matches_search", lambda *a, **k: True):
            results, failures = discovery_scan.scan_sources(terms, "country", sources, [], [], selected_places=[ZURICH])
        hosts = [call["host"] for call in fake.calls]
        self.assertEqual(hosts.count("rest.arbeitsagentur.de"), 0)  # no German place chosen
        self.assertEqual(hosts.count("www.job-room.ch"), 12)  # its limit per scan
        self.assertEqual(hosts.count("ictjobs.ch"), 12)
        self.assertEqual(hosts.count("germantechjobs.de") + hosts.count("swissdevjobs.ch"), 2)  # one list each
        self.assertEqual({record["source"] for record in results}, {"job-room", "ictjobs", "germantechjobs", "swissdevjobs"})
        self.assertIn("job-room.ch · arbeit.swiss searched the first 12 phrases only. To cover the others, tick only those and search again.", failures)
        self.assertEqual(discovery_scan.PHRASE_SOURCE_LIMITS["Bundesagentur für Arbeit (Germany)"], 25)
        self.assertEqual(discovery_scan.count_steps(terms, sources), len(terms) + 1)  # a step per phrase, then the two lists

    def test_a_failing_source_does_not_stop_the_others(self):
        def broken(url, label, **kwargs):
            if "job-room" in url:
                raise SourceError("job-room.ch (arbeit.swiss) returned HTTP 403.")
            return FakeRequests()(url, label, **kwargs)

        with mock.patch.object(apis, "_request_json", broken), mock.patch.object(discovery_scan, "_record_matches_search", lambda *a, **k: True):
            results, failures = discovery_scan.scan_sources(["Data Analyst"], "country", {"job-room.ch · arbeit.swiss (Switzerland)", "SwissDevJobs (Switzerland)"},
                                                            [], [], selected_places=[ZURICH])
        self.assertEqual(failures, ["job-room.ch · arbeit.swiss · Data Analyst: job-room.ch (arbeit.swiss) returned HTTP 403."])
        self.assertEqual({record["source"] for record in results}, {"swissdevjobs"})


if __name__ == "__main__":
    unittest.main()
