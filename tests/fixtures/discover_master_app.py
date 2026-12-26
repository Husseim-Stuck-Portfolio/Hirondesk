"""Discover jobs page with fictional sources, for tests/test_discover_master_page.py."""
import os, sys
sys.path.insert(0, os.environ["HIRONDESK_SRC"])
from unittest import mock
import streamlit as st
from application_autopilot.views import discover as d
from application_autopilot import discovery_scan as scan
def arbeitnow(term, **kwargs):
    return [{"slug": "shared", "title": "Data Analyst (m/w/d)", "company_name": "Example GmbH", "location": "Berlin", "url": "https://jobs.example.com/shared"},
            {"slug": term, "title": f"{term} (m/w/d)", "company_name": "Sample AG", "location": "Berlin", "url": f"https://jobs.example.com/{term.replace(' ', '-')}"}]
with mock.patch.object(scan, "arbeitnow_search_jobs", arbeitnow), mock.patch.object(d, "_rxresume_phone_sync_panel", lambda: None), mock.patch.object(scan, "_record_matches_search", lambda *a, **k: True):
    tracked = [{"id": 99, "url": "https://jobs.example.com/shared", "status": "shortlisted", "title": "Data Analyst (m/w/d)", "company": "Example GmbH", "location": "Berlin"}]
    import sqlite3
    from application_autopilot.db import database_path
    try:
        con = sqlite3.connect(database_path()); con.row_factory = sqlite3.Row
        tracked += [dict(row) for row in con.execute("select id, url, status, title, company, location from jobs")]
        con.close()
    except sqlite3.Error:
        pass
    d._discovery_workspace_tab({"applications": []}, tracked, {})
