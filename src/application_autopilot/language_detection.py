from __future__ import annotations

import re
from urllib.parse import urlsplit

# Job boards such as EnglishJobs.de keep only a short card summary and link out to the employer's
# posting. A summary this short says little about the posting's real language.
SHORT_POSTING_WORDS = 120
# Boards whose stored text is their own summary, written in English also for postings in German:
# there, a short English text cannot tell the posting's language.
SUMMARY_ONLY_HOSTS = {"englishjobs.de"}
# A source that states the posting's language ("Language: German", as the GermanTechJobs and SwissDevJobs lists do).
_STATED_LANGUAGE = re.compile(r"\b(?:language|sprache)\s*:\s*(english|englisch|german|deutsch)\b", re.IGNORECASE)


_GERMAN_WORDS = {
    "aber", "ab", "als", "an", "auch", "auf", "aus", "bei", "beim", "bis", "bist", "bitte",
    "das", "dass", "dem", "den", "der", "des", "die", "diese", "diesem", "diesen", "dieser",
    "du", "durch", "ein", "eine", "einem", "einen", "einer", "eines", "für", "geeignet", "gesucht",
    "haben", "hier", "ihre", "ihren", "ihrer", "im", "in", "ist", "kann", "können", "mit", "nach",
    "oder", "sich", "sie", "sind", "stellen", "und", "unser", "unsere", "unsere", "vom", "von", "vor",
    "werden", "wie", "wir", "wird", "wirken", "zu", "zum", "zur", "über", "berufserfahrung", "kenntnisse",
    "bewerbung", "aufgaben", "anforderungen", "stellenangebot", "stellenanzeige", "verantwortung", "arbeitgeber",
    # more words that only German uses, so a short German summary is recognised
    "nicht", "noch", "sowie", "bzw", "sehr", "gute", "guten", "gutes", "erste", "ersten", "mehr", "neue", "neuen", "bieten",
    "suchen", "erfahrung", "deine", "deinen", "dein", "dich", "dir", "uns", "unserem", "unseren", "wenn", "weil", "damit",
    "dabei", "sowohl", "zwischen", "innerhalb", "hast", "mitarbeiter", "mitarbeiterin", "stelle", "unternehmen", "vollzeit",
    "teilzeit", "kenntnisse", "deutschkenntnisse", "studium", "ausbildung", "wünschenswert", "vorteil",
}
_ENGLISH_WORDS = {
    "a", "about", "an", "and", "are", "as", "at", "be", "by", "can", "experience", "for", "from",
    "have", "how", "in", "is", "it", "job", "join", "looking", "of", "on", "or", "our", "role", "skills",
    "team", "the", "their", "this", "to", "we", "what", "when", "where", "which", "who", "will", "with",
    "work", "you", "your", "responsibilities", "requirements", "qualifications", "apply", "application", "seeking",
    # more words that only English uses, so a short English excerpt is recognised
    "that", "these", "those", "into", "they", "them", "there", "than", "then", "were", "has", "had", "been", "does",
    "not", "but", "if", "only", "very", "such", "other", "more", "most", "new", "each", "every", "both", "while", "its",
    "building", "help", "helping", "make", "makes", "including", "across", "within", "through", "strong", "ability",
    "knowledge", "tasks", "develop", "years", "opportunity",
}


def detect_text_language(text: object) -> tuple[str, str, int, int]:
    """Return a simple explainable English/German estimate and evidence counts."""
    words = re.findall(r"[a-zäöüß]+", str(text or "").casefold())
    german_hits = sum(word in _GERMAN_WORDS for word in words)
    english_hits = sum(word in _ENGLISH_WORDS for word in words)
    german_hits += 2 * sum(character in str(text or "").casefold() for character in "äöüß")
    if german_hits >= 3 and german_hits > english_hits:
        return "German", "high" if german_hits >= english_hits + 4 else "medium", german_hits, english_hits
    if english_hits >= 3 and english_hits >= german_hits:
        return "English", "high" if english_hits >= german_hits + 4 else "medium", german_hits, english_hits
    return "English", "low", german_hits, english_hits


def _host(job: dict) -> str:
    for key in ("url", "canonical_url"):
        host = (urlsplit(str(job.get(key) or "")).hostname or "").casefold()
        if host:
            return host.removeprefix("www.")
    return ""


def detect_job_language(job: dict) -> dict[str, object]:
    """Estimate the main language from a posting's title and visible text.

    A long posting text decides by its wording. A short one decides only when it is clear: a German text means a
    German posting, and a clearly English one an English posting, unless it is a board's own summary (EnglishJobs.de).
    A stated posting language ("Language: German") wins. Otherwise the result is English with low confidence (unsure)."""
    title = str(job.get("title") or "")
    description = str(job.get("description_text") or "")
    if not description:
        description = re.sub(r"<[^>]+>", " ", str(job.get("description_html") or ""))
    text = f"{title} {title} {description}"
    language, confidence, german_hits, english_hits = detect_text_language(text)
    short_text = len(re.findall(r"\w+", description, flags=re.UNICODE)) < SHORT_POSTING_WORDS
    stated = _STATED_LANGUAGE.search(description)
    if stated:
        language, confidence = ("German" if stated.group(1).casefold() in {"german", "deutsch"} else "English"), "high"
    elif short_text or len(re.findall(r"\w+", text, flags=re.UNICODE)) < 25:
        if german_hits >= 3 and german_hits >= english_hits + 2:
            language, confidence = "German", "medium"
        elif english_hits >= 4 and english_hits >= german_hits + 3 and _host(job) not in SUMMARY_ONLY_HOSTS:
            language, confidence = "English", "medium"
        else:
            language, confidence = "English", "low"
    return {
        "language": language,
        "confidence": confidence,
        "german_signals": german_hits,
        "english_signals": english_hits,
        "short_text": short_text,
    }
