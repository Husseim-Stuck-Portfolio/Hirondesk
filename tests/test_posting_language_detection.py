"""Posting language: a short job-board summary must not decide the language of the documents."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from application_autopilot.language_detection import detect_job_language  # noqa: E402

# Fictional card summary in the style of a job board that links out to the employer's German posting.
CARD_SUMMARY = (
    "Quality Engineer (m/w/d) at Example Werkzeugbau GmbH in Musterstadt. We are looking for a quality engineer "
    "with experience in measurement and supplier audits to join our team. Apply on the employer's website."
)

GERMAN_POSTING = " ".join([
    "Wir suchen für unser Team in Musterstadt eine Qualitätsingenieurin oder einen Qualitätsingenieur.",
    "Ihre Aufgaben sind die Planung von Prüfungen, die Bewertung von Lieferanten und die Pflege der Dokumentation.",
    "Sie haben ein abgeschlossenes Studium und erste Berufserfahrung in der Qualitätssicherung.",
    "Sehr gute Deutschkenntnisse und gute Englischkenntnisse sind für diese Stelle erforderlich.",
    "Wir bieten Ihnen flexible Arbeitszeiten, eine strukturierte Einarbeitung und ein freundliches Team.",
] * 3)

ENGLISH_POSTING = " ".join([
    "We are looking for a data analyst to join our team in Example City.",
    "You will build dashboards, clean data and work with the product team on what to measure next.",
    "Your experience with SQL and Python helps you turn questions into clear answers for the business.",
    "We offer flexible hours, a learning budget and a friendly team who reviews each other's work.",
    "If this sounds like you, apply with your CV and tell us about a project you are proud of.",
] * 3)


# Fictional short texts in the style of the sources that keep only the start of a posting.
REMOTE_EXCERPT = ("Example Remote Ltd is seeking a highly skilled Data Engineer to join our dynamic team. "
                  "· Mid-level · Data Engineer, Data Engineering")
GERMAN_EXCERPT = "Für unser Team in Musterstadt suchen wir eine Datenanalystin oder einen Datenanalysten mit Erfahrung in SQL."
TECH_LIST = "Senior · Full-Time · Python, SQL, Airflow · Salary EUR 60,000–75,000 per year · Language: German"
CLICKOUT = "https://englishjobs.de/clickout/example-card"


class PostingLanguageTests(unittest.TestCase):
    def test_short_card_summary_is_low_confidence(self) -> None:
        # EnglishJobs.de writes its own English card summary, also for postings that are in German.
        detection = detect_job_language({"title": "Quality Engineer (m/w/d)", "description_text": CARD_SUMMARY, "url": CLICKOUT})
        self.assertEqual((detection["language"], detection["confidence"]), ("English", "low"))
        self.assertTrue(detection["short_text"])

    def test_a_short_but_clear_english_excerpt_is_english(self) -> None:
        detection = detect_job_language({"title": "Data Engineer", "description_text": REMOTE_EXCERPT, "url": "https://himalayas.app/companies/example/jobs/1"})
        self.assertEqual((detection["language"], detection["confidence"]), ("English", "medium"))
        self.assertTrue(detection["short_text"])

    def test_a_short_german_summary_is_german(self) -> None:
        for url in ("https://jobs.example.de/1", CLICKOUT):  # a German summary means a German posting, wherever it comes from
            detection = detect_job_language({"title": "Datenanalyst (m/w/d)", "description_text": GERMAN_EXCERPT, "url": url})
            self.assertEqual((detection["language"], detection["confidence"]), ("German", "medium"))

    def test_a_stated_posting_language_wins(self) -> None:
        detection = detect_job_language({"title": "Data Engineer", "description_text": TECH_LIST, "url": "https://germantechjobs.de/jobs/example"})
        self.assertEqual((detection["language"], detection["confidence"]), ("German", "high"))
        english = detect_job_language({"title": "Datenanalyst", "description_text": TECH_LIST.replace("German", "English")})
        self.assertEqual((english["language"], english["confidence"]), ("English", "high"))

    def test_unclear_text_is_unsure_and_english(self) -> None:
        for text in ("Senior · Full-Time · Python, SQL", "Data · Daten · Analyse und Reporting for the team"):
            detection = detect_job_language({"title": "Data Analyst", "description_text": text})
            self.assertEqual((detection["language"], detection["confidence"]), ("English", "low"), text)

    def test_full_german_posting_is_german_with_high_confidence(self) -> None:
        detection = detect_job_language({"title": "Qualitätsingenieur (m/w/d)", "description_text": GERMAN_POSTING})
        self.assertEqual((detection["language"], detection["confidence"]), ("German", "high"))
        self.assertFalse(detection["short_text"])

    def test_full_english_posting_stays_english_with_high_confidence(self) -> None:
        detection = detect_job_language({"title": "Data Analyst", "description_text": ENGLISH_POSTING})
        self.assertEqual((detection["language"], detection["confidence"]), ("English", "high"))


class QueueLanguageTests(unittest.TestCase):
    def _queue(self, job: dict, languages: dict[int, str] | None) -> list[dict]:
        from application_autopilot import web_pages

        captured: list[dict] = []
        drafts = SimpleNamespace(enqueue=lambda entries, _directory: captured.extend(entries) or entries,
                                 set_paused=lambda *args, **kwargs: None, start_worker=lambda *args, **kwargs: None)
        with mock.patch.object(web_pages, "_brief_inputs", return_value={"evidence": {}, "answers": [], "master": None, "german": Path("de.json")}), \
                mock.patch.object(web_pages, "integrity_for", return_value={"verdict": "ok"}), \
                mock.patch.object(web_pages, "angle_for", return_value={"angle": "a", "profile": "p"}), \
                mock.patch.object(web_pages, "resolve_base_resume", return_value=None), \
                mock.patch.object(web_pages, "brief_section", return_value=""), \
                mock.patch.object(web_pages, "build_application_brief", return_value=Path("workspace/brief.md")) as brief, \
                mock.patch.object(web_pages, "draft_output_names", side_effect=lambda language, angle: (f"cv-{language}", f"letter-{language}")), \
                mock.patch.object(web_pages, "_drafts", drafts), \
                mock.patch.object(web_pages, "_queue_snapshot", SimpleNamespace(clear=lambda: None)), \
                mock.patch.object(web_pages, "_data", return_value=Path("data")):
            web_pages.queue_drafts(SimpleNamespace(project_root="."), [job], languages)
        self.assertEqual(brief.call_args.kwargs["language"], captured[0]["language"])
        return captured

    def test_chosen_language_overrides_the_summary(self) -> None:
        job = {"id": 7, "title": "Quality Engineer (m/w/d)", "company": "Example GmbH", "description_text": CARD_SUMMARY}
        self.assertEqual(self._queue(job, {7: "German"})[0]["language"], "German")

    def test_without_a_choice_the_detected_language_is_used(self) -> None:
        job = {"id": 8, "title": "Qualitätsingenieur (m/w/d)", "company": "Example GmbH", "description_text": GERMAN_POSTING}
        self.assertEqual(self._queue(job, None)[0]["language"], "German")


class DraftTableLanguageTests(unittest.TestCase):
    def test_the_table_shows_a_language_and_flags_the_unsure_ones(self) -> None:
        from application_autopilot import web_pages

        self.assertEqual(web_pages._batch_language({"title": "Data Engineer", "description_text": REMOTE_EXCERPT}), ("English", False))
        self.assertEqual(web_pages._batch_language({"title": "Quality Engineer", "description_text": CARD_SUMMARY, "url": CLICKOUT}), ("English", True))
        self.assertEqual(web_pages._batch_language({"title": "Datenanalyst", "description_text": GERMAN_EXCERPT}), ("German", False))

    def test_unsure_roles_get_a_small_note_and_a_shaded_cell(self) -> None:
        from application_autopilot import web_pages

        roles = [{"id": 1, "title": "Data Engineer", "company": "Example Ltd"}, {"id": 2, "title": "BI Analyst", "company": "Sample AG"}]
        note = web_pages._unsure_language_note(roles)
        self.assertTrue(note.startswith("⚠️ Language unsure for Data Engineer @ Example Ltd, BI Analyst @ Sample AG"))
        self.assertIn("drafted in English", note)
        self.assertEqual(web_pages._unsure_language_note([]), "")
        rows = [{"ID": 1, "Language": "English"}, {"ID": 2, "Language": "German"}]
        styles = web_pages._language_cell_styles(rows, {1})
        self.assertTrue(styles[0].startswith("background-color"))
        self.assertEqual(styles[1], "")


if __name__ == "__main__":
    unittest.main()
