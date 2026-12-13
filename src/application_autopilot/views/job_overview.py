"""Job overview: every saved job, grouped by where it stands."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import streamlit as st

from application_autopilot import role_marks, saved_for_later, web_pages
from application_autopilot.application_insights import import_label, recent_rxresume_imports
from application_autopilot.sources import SourceError
from application_autopilot.web_common import PROJECT_ROOT, STATUS_LABELS, _page_hero, _stable_widget_key
from application_autopilot.web_jobs import _job_visual_status, _mark_jobs_rejected
from application_autopilot.web_search import _search_keywords


RX_RECENT_CLUSTER = "📱 From Reactive Resume · 7 days"


JOB_OVERVIEW_CLUSTERS = (
    ("All positions", None),
    (RX_RECENT_CLUSTER, set()),
    ("Discovery", {"discovered", "reviewing"}),
    ("Saved for later", set()),
    ("Shortlist", {"shortlisted"}),
    ("Preparation", {"preparing", "ready_for_review"}),
    ("Saved in RxResume", {"rxresume_saved"}),
    ("Applied", {"submitted_verified", "submission_unknown"}),
    ("Hiring process", {"screening", "interview", "offer"}),
    ("Outcomes", {"rejected", "not_interested", "closed"}),
)


def overview_figures(visible: list[dict], parked: set[int]) -> dict[str, int]:
    """The figures at the top of Job overview. Roles saved for later are not counted, only shown on their own."""
    counted = [job for job in visible if int(job.get("id") or 0) not in parked]
    return {
        "positions": len(counted),
        "active": sum(job.get("status") not in {"rejected", "not_interested", "closed"} for job in counted),
        "rejected": sum(job.get("status") == "rejected" for job in counted),
        "saved_for_later": len(visible) - len(counted),
        "rx_failed": sum(((job.get("integrations") or {}).get("rxresume") or {}).get("state") == "failed" for job in counted),
    }


def _job_overview_tab(jobs: list[dict]) -> None:
    _page_hero(
        "Every position · one table",
        "Job overview",
        "See every saved and imported role grouped by where it stands. Reject a position from a card or select several rows here; rejected roles stay in your history and are kept out of future processing.",
    )
    query = st.text_input(
        "Find a company, role, or location",
        placeholder="Search all positions",
        key="job_overview_query",
    ).casefold().strip()
    visible = [
        job for job in jobs
        if not query or query in " ".join(str(job.get(field) or "") for field in ("company", "title", "location")).casefold()
    ]
    parked_overview = saved_for_later.parked_ids()
    figures = overview_figures(visible, parked_overview)
    metrics = st.columns(5)
    metrics[0].metric("Positions in view", figures["positions"], help="Roles saved for later are not counted here; they have their own figure.")
    metrics[1].metric("Active", figures["active"])
    metrics[2].metric("Rejected", figures["rejected"])
    metrics[3].metric("Saved for later", figures["saved_for_later"])
    metrics[4].metric("RxResume updates to retry", figures["rx_failed"])
    st.caption("The cluster tabs below are just views of the same inventory. Your pipeline stage and application history are kept on each row.")
    st.caption("Color key: ⭐🟧 starred (always on top) · 🟩 applied in the last 2 months · 🟥 applied 2 to <6 months ago · 🟨 possible duplicate · 🟦 in your pipeline and not yet applied. Stars come first, then recent application colors, then duplicate highlighting.")

    marks = role_marks.load_marks()
    held_by_job = {int(key): role_marks.held_interviews(value.get("interviews", [])) for key, value in marks.items()}
    recent_rx = recent_rxresume_imports()
    if recent_rx:
        st.info(f"📱 {len(recent_rx)} role(s) came in from Reactive Resume in the last 7 days. They are marked in the Imported column "
                f"with the date and time, and listed together under “{RX_RECENT_CLUSTER}”.")

    def in_cluster(job: dict, label: str, statuses: set | None) -> bool:
        # a role saved for later sits only in "Saved for later" (and All positions), never in its old stage's list
        parked = int(job["id"]) in parked_overview
        if label == RX_RECENT_CLUSTER:  # an extra view: these roles also stay in their stage's list
            return int(job["id"]) in recent_rx
        if label == "Saved for later":
            return parked
        return statuses is None or (job.get("status") in statuses and not parked)

    cluster_tabs = st.tabs([
        f"{label} · {sum(in_cluster(job, label, cluster) for job in visible)}"
        for label, cluster in JOB_OVERVIEW_CLUSTERS
    ])
    for tab, (label, statuses) in zip(cluster_tabs, JOB_OVERVIEW_CLUSTERS):
        with tab:
            cluster_jobs = [job for job in visible if in_cluster(job, label, statuses)]
            if not cluster_jobs:
                st.info("No positions in this group yet.")
                continue
            import pandas as pd

            rows = []
            for job in cluster_jobs:
                rx_sync = ((job.get("integrations") or {}).get("rxresume") or {})
                rx_state = str(rx_sync.get("state") or "")
                visual_status = _job_visual_status(job)
                if rx_state == "failed":
                    tracker_state = "Update needed"
                elif rx_state in {"synced", "already_exists"}:
                    tracker_state = "Connected"
                else:
                    tracker_state = "Not linked"
                rows.append({
                    "id": int(job["id"]),
                    "Select": False,
                    "Score": web_pages.score_of(SimpleNamespace(project_root=PROJECT_ROOT, search_keywords=_search_keywords), job),
                    "Position": str(job.get("title") or "Role not listed"),
                    "Company": str(job.get("company") or "Company not listed"),
                    "Location": str(job.get("location") or ""),
                    "Cluster": _job_cluster_label(job) if label == RX_RECENT_CLUSTER else label if statuses is not None else ("Saved for later" if int(job["id"]) in parked_overview else _job_cluster_label(job)),
                    "Current state": ("🅿️ Saved for later · " if int(job["id"]) in parked_overview else "")
                                     + STATUS_LABELS.get(str(job.get("status") or ""), str(job.get("status") or "Unknown")),
                    "Visual signal": f"{visual_status['symbol']} {visual_status['label']}" if visual_status else "",
                    "Imported": ("📱 " + import_label(recent_rx[int(job["id"])]).removeprefix("Imported from ")) if int(job["id"]) in recent_rx else "",
                    "Updated": str(job.get("status_updated_at") or "")[:10],
                    "Last applied": str(job.get("latest_applied_on") or "Not recorded"),
                    "Interviews": interview_summary(held_by_job.get(int(job["id"]), [])),
                    "Edit interviews": False,
                    "Listing": "Hidden duplicate" if job.get("duplicate_of_job_id") else "Current",
                    "RxResume": tracker_state,
                    "Posting": str(job.get("url") or ""),
                })
            everything, version = web_pages.select_all_table_box(_stable_widget_key("job_overview_select_all", label), f"Select all {len(rows)} positions")
            for row in rows:
                row["Select"] = everything
            frame = pd.DataFrame(rows).set_index("id")
            saves_key = _stable_widget_key("job_overview_interview_saves", label)
            editor_key = _stable_widget_key("job_overview_table", label) + f"_{version}_{st.session_state.get(saves_key, 0)}"
            edited = st.data_editor(
                frame,
                key=editor_key,
                hide_index=True,
                width="stretch",
                num_rows="fixed",
                row_height=42,
                column_order=["Select", "Score", "Position", "Company", "Interviews", "Edit interviews", "Location", "Cluster", "Current state", "Imported", "Visual signal", "Updated", "Last applied", "Listing", "RxResume", "Posting"],
                column_config={
                    "Select": st.column_config.CheckboxColumn("Select"),
                    "Score": st.column_config.ProgressColumn("Score", min_value=0, max_value=100, format="%d", width="small"),
                    "Position": st.column_config.TextColumn("Position", disabled=True, width="large"),
                    "Company": st.column_config.TextColumn("Company", disabled=True, width="medium"),
                    "Location": st.column_config.TextColumn("Location", disabled=True, width="medium"),
                    "Cluster": st.column_config.TextColumn("Cluster", disabled=True, width="small"),
                    "Current state": st.column_config.TextColumn("Current state", disabled=True, width="medium"),
                    "Visual signal": st.column_config.TextColumn("Color signal", disabled=True, width="large"),
                    "Imported": st.column_config.TextColumn("Imported", disabled=True, width="medium",
                                                            help="Roles brought in from Reactive Resume in the last 7 days, with the import date and time."),
                    "Updated": st.column_config.TextColumn("Updated", disabled=True, width="small"),
                    "Last applied": st.column_config.TextColumn("Last applied", disabled=True, width="small"),
                    "Interviews": st.column_config.TextColumn(
                        "🎤 Interviews had", disabled=True, width="medium",
                        help="How many interviews you had for this role, and when. Tick ✏️ next to it to change them."),
                    "Edit interviews": st.column_config.CheckboxColumn(
                        "✏️", width="small",
                        help="Click to set how many interviews you had for this role and the date of each. They count in Reports & salary, "
                             "the interviews-per-month chart and the report for the Agentur für Arbeit."),
                    "Listing": st.column_config.TextColumn("Listing", disabled=True, width="small"),
                    "RxResume": st.column_config.TextColumn("RxResume", disabled=True, width="small"),
                    "Posting": st.column_config.LinkColumn("Original posting", display_text="Open ↗", disabled=True, width="small"),
                },
            )
            to_edit = [int(job_id) for job_id, row in edited.iterrows() if bool(row.get("Edit interviews"))]
            if to_edit:
                st.session_state[saves_key] = st.session_state.get(saves_key, 0) + 1  # the tick is cleared on the next run
                job = next(item for item in cluster_jobs if int(item["id"]) == to_edit[0])
                _interviews_dialog(job, held_by_job.get(int(job["id"]), []))
            selected_ids = {int(job_id) for job_id, row in edited.iterrows() if bool(row.get("Select"))}
            selected_jobs = [job for job in cluster_jobs if int(job["id"]) in selected_ids]
            if selected_jobs:
                st.caption(f"{len(selected_jobs)} position(s) selected")
                action_col, retry_col = st.columns([1.4, 1.8])
                if action_col.button("Mark selected rejected", type="primary", key=f"overview_reject_{len(cluster_jobs)}_{label}"):
                    try:
                        result = _mark_jobs_rejected(selected_jobs)
                    except (SourceError, ValueError) as exc:
                        st.error(f"Could not reject the selected positions: {exc}")
                    else:
                        st.success(f"Rejected locally: {result['local_rejected']} · Reactive Resume updated: {result['rxresume_synced']} · Needs attention: {result['rxresume_failed']}")
                        if result["rxresume_failed"]:
                            with st.expander("Review Reactive Resume updates"):
                                for item in result["results"]:
                                    if item["state"] == "failed":
                                        st.warning(f"Job #{item['job_id']}: {item['detail']}")
                        st.rerun()
                retryable = [
                    job for job in selected_jobs
                    if job.get("status") == "rejected"
                    and ((job.get("integrations") or {}).get("rxresume") or {}).get("state") == "failed"
                ]
                if retry_col.button("Retry rejected RxResume updates", disabled=not retryable, key=f"overview_retry_rejected_{len(cluster_jobs)}_{label}"):
                    result = _mark_jobs_rejected(retryable)
                    st.success(f"Reactive Resume updated: {result['rxresume_synced']} · Still needs attention: {result['rxresume_failed']}")
                    st.rerun()


def interview_summary(held: list[dict]) -> str:
    """What the Interviews cell shows: the number and the dates, e.g. "2 · 12.11.2026, 03.12.2026"."""
    if not held:
        return "—"
    dates = sorted(item["date"] for item in held if item.get("date"))
    shown = ", ".join(date.fromisoformat(day).strftime("%d.%m.%Y") for day in dates[-3:])
    undated = len(held) - len(dates)
    return f"{len(held)}" + (f" · {'… ' if len(dates) > 3 else ''}{shown}" if shown else "") + (f" · {undated} without date" if undated and dates else "")


@st.dialog("🎤 Interviews you had", width="large")
def _interviews_dialog(job: dict, held: list[dict]) -> None:
    """How many interviews you had for one role, and when. The rounds on the role card are the same ones."""
    job_id = int(job["id"])
    company = str(job.get("company") or "this company")
    held = sorted(held, key=lambda item: (item.get("date") or "9999", item.get("created_at", "")))
    st.markdown(f"**{job.get('title') or 'Role'}** · {company}")
    count = st.number_input(f"How many interviews did you have with {company} for this role?", min_value=0, max_value=15,
                            value=len(held), step=1, key=f"iv_dialog_count_{job_id}")
    stages = list(role_marks.INTERVIEW_STAGES)
    rounds = []
    for index in range(int(count)):
        existing = held[index] if index < len(held) else {}
        day_col, stage_col = st.columns(2)
        when = day_col.date_input(f"Interview {index + 1} · date", value=date.fromisoformat(existing["date"]) if existing.get("date") else None,
                                  max_value=date.today(), format="DD.MM.YYYY", key=f"iv_dialog_date_{job_id}_{index}",
                                  help="Leave empty if you do not remember; it still counts, just not per month.")
        stage = stage_col.selectbox("Stage", stages, index=stages.index(existing["stage"]) if existing.get("stage") in stages else len(stages) - 1,
                                    key=f"iv_dialog_stage_{job_id}_{index}")
        if existing.get("note") or existing.get("questions") or existing.get("feedback"):
            st.caption("Has notes, questions or feedback from the role card; they are kept.")
        rounds.append({"id": existing.get("id"), "date": when.isoformat() if when else "", "stage": stage})
    if int(count) < len(held):
        removed = held[int(count):]
        detailed = sum(bool(item.get("note") or item.get("questions") or item.get("feedback")) for item in removed)
        st.warning(f"Saving removes the last {len(removed)} interview(s)" + (f", {detailed} of them with notes or questions" if detailed else "") + ".")
    upcoming = [item for item in role_marks.interviews_for(job_id) if item not in held and not item.get("done") and not item.get("outcome")]
    if upcoming:
        st.caption(f"{len(upcoming)} interview(s) still to come are kept; change them on the role card (🎤 Interview).")
    if st.button("Save interviews", type="primary", width="stretch", key=f"iv_dialog_save_{job_id}"):
        role_marks.set_held_interviews(job_id, rounds, company=str(job.get("company") or ""))
        st.toast(f"Saved {len(rounds)} interview(s) for {company}.")
        st.rerun()


def _job_cluster_label(job: dict) -> str:
    status = str(job.get("status") or "")
    for label, statuses in JOB_OVERVIEW_CLUSTERS:
        if statuses and status in statuses:
            return label
    return "Other"
