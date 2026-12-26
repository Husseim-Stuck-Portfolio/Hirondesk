import os, sys
sys.path.insert(0, os.environ["HIRONDESK_SRC"])
from unittest import mock
import streamlit as st
from application_autopilot.views import discover as d
from application_autopilot import discovery_scan as scan  # the searching lives here; the page shows it

calls = st.session_state.setdefault("calls", [])
STOP_AT = os.environ.get("STOP_AT", "")

def arbeitnow(term, **kwargs):
    calls.append(("arbeitnow", term))
    if term == STOP_AT:
        raise RuntimeError("stopped here")
    shared = {"slug": "shared", "title": "Data Analyst (m/w/d)", "company_name": "Example GmbH", "location": "Musterstadt", "url": "https://jobs.example.com/shared"}
    own = {"slug": term, "title": f"{term} role", "company_name": "Sample AG", "location": "Musterstadt", "url": f"https://jobs.example.com/{term.replace(' ', '-')}"}
    return [shared, own]

def hiringcafe(term, **kwargs):
    calls.append(("hiringcafe", term))
    return []

def board(slug, company=""):
    calls.append(("board", slug))
    return [{"source": "greenhouse", "source_key": "b1", "title": "BI Analyst", "company": company, "url": "https://boards.example.com/b1"}]

with mock.patch.object(scan, "arbeitnow_search_jobs", arbeitnow), mock.patch.object(scan, "hiringcafe_search_jobs", hiringcafe), \
        mock.patch.dict(scan.BOARD_PROVIDERS, {"greenhouse": board}), mock.patch.object(scan, "_record_matches_search", lambda *a, **k: True):
    terms = [f"Phrase {n}" for n in range(1, 8)]
    st.session_state["results"] = d._run_scan_in_order(
        terms, "germany", {"Arbeitnow public API", "HiringCafe read-only search", "Saved company boards"},
        [{"provider": "greenhouse", "slug": "example", "company": "Example Boards"}], [], "")
