"""Activity report: the postings reviewed in Discover jobs, with the decision taken."""

from __future__ import annotations

import io
import sys
import tempfile
import unittest
import zipfile
from datetime import date, datetime, time, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from application_autopilot import agency_report as agency, discovery_master, discovery_reviews  # noqa: E402

TODAY = date.today()


def decided(days_ago: int) -> str:
    """A decision time at noon, local time, so the local day is the same everywhere."""
    return datetime.combine(TODAY - timedelta(days=days_ago), time(12)).astimezone().isoformat(timespec="seconds")


ENTRIES = [
    {"title": "Data Analyst (m/w/d)", "company": "Beispiel GmbH", "location": "Musterstadt", "source": "Arbeitnow public API",
     "decision": "not_appropriate", "decided_at": decided(3)},
    {"title": "BI Analyst", "company": "Sample AG", "location": "Musterdorf", "source": "EURES (Europe)", "decision": "shortlisted", "decided_at": decided(10)},
    {"title": "Reporting Analyst", "company": "Example SA", "location": "Luxembourg", "source": "EURES (Europe)", "decision": "pipeline", "decided_at": decided(60)},
    {"title": "Moved back", "company": "Other AG", "location": "Musterdorf", "source": "Arbeitnow", "decision": "", "decided_at": decided(2)},
]


class ReviewedPostingsReportTests(unittest.TestCase):
    def test_rows_of_the_period_with_the_decision(self):
        rows = agency.reviewed_rows(ENTRIES, [agency.last_days(30, TODAY)], "de")
        self.assertEqual([(row["title"], row["decision"]) for row in rows],
                         [("BI Analyst", "In engerer Auswahl"), ("Data Analyst (m/w/d)", "Nicht passend")])  # oldest first; 60 days ago and no decision are left out
        self.assertEqual(rows[1]["date"], (TODAY - timedelta(days=3)).strftime("%d.%m.%Y"))
        english = agency.reviewed_rows(ENTRIES, [agency.last_days(90, TODAY)], "en")
        self.assertEqual([row["decision"] for row in english], ["Added to the pipeline", "Shortlisted", "Not appropriate"])
        self.assertEqual(english[0]["date"], (TODAY - timedelta(days=60)).isoformat())

    def test_the_section_is_in_the_report_when_chosen(self):
        data = agency.activity([], [], [agency.last_days(30, TODAY)], language="de")
        data["reviewed"] = agency.reviewed_rows(ENTRIES, [agency.last_days(30, TODAY)], "de")
        content = agency.build_content(data, {"language": "de", "sections": ["summary", "reviewed"]})
        section = next(item for item in content["sections"] if item["key"] == "reviewed")
        self.assertEqual(section["heading"], "Geprüfte Stellenangebote (2)")
        self.assertEqual(section["table"]["headers"], ["Datum", "Arbeitgeber", "Stelle", "Ort", "Quelle", "Entscheidung"])
        self.assertEqual(section["table"]["rows"][0][1:], ["Sample AG", "BI Analyst", "Musterdorf", "EURES (Europe)", "In engerer Auswahl"])
        with zipfile.ZipFile(io.BytesIO(agency.to_docx(content))) as archive:
            document = archive.read("word/document.xml").decode()
        self.assertIn("Geprüfte Stellenangebote (2)", document)
        self.assertIn("Nicht passend", document)
        from pypdf import PdfReader

        text = "".join(page.extract_text() for page in PdfReader(io.BytesIO(agency.to_pdf(content))).pages)
        self.assertIn("Geprüfte Stellenangebote (2)", text)
        self.assertIn("In engerer Auswahl", text)
        # not chosen: not in the report; chosen with nothing in the period: says so
        self.assertNotIn("reviewed", [item["key"] for item in agency.build_content(data, {"language": "de", "sections": ["summary"]})["sections"]])
        empty = agency.build_content({**data, "reviewed": []}, {"language": "en", "sections": ["reviewed"]})["sections"][0]
        self.assertEqual((empty["heading"], empty["paragraphs"], empty["table"]), ("Postings reviewed (0)", ["No entries in this period."], None))

    def test_decisions_made_in_discover_reach_the_report(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            run = discovery_master.start_run("Search", folder)
            discovery_master.add_results([{"title": "Data Analyst", "company": "Beispiel GmbH", "location": "Musterstadt",
                                           "url": "https://jobs.example.com/1", "source": "arbeitnow"}],
                                         run_id=run, search_name="Search", query="Data Analyst", region="country", directory=folder)
            discovery_reviews.record(discovery_master.items(folder), "not_appropriate", folder)
            rows = agency.reviewed_rows(discovery_reviews.reviewed(discovery_reviews.load(folder)), [agency.last_days(7, TODAY)], "de")
        self.assertEqual([(row["title"], row["company"], row["decision"]) for row in rows], [("Data Analyst", "Beispiel GmbH", "Nicht passend")])


if __name__ == "__main__":
    unittest.main()
