"""Skill intelligence: the skills job ads ask for, and what you are learning."""

from __future__ import annotations

import html as html_lib
import json
from datetime import date, datetime, timezone
from urllib.parse import urlsplit

import streamlit as st

from application_autopilot import ui_theme as ui
from application_autopilot.candidate_skills import load_skill_overrides, save_skill_overrides
from application_autopilot.matching import load_candidate_evidence
from application_autopilot.skill_intelligence import SKILL_ALIASES, SKILL_GROUPS, SCOPES, analyze_skill_demand, heatmap_groups, jobs_in_scope
from application_autopilot.web_common import (
    PROJECT_ROOT,
    STATUS_LABELS,
    _load_local_settings,
    _load_skill_learning,
    _save_local_settings,
    _page_hero,
    _skill_learning_path,
    _stable_widget_key,
)


LEARNING_STAGES = ("Not started", "Learning", "Practicing", "Ready to demonstrate")


def _save_skill_learning(value: dict) -> None:
    path = _skill_learning_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


@st.cache_data(show_spinner=False, max_entries=8)
def _cached_skill_demand(jobs: list[dict], candidate_skills: list[str], custom_skills: list[dict]) -> dict:
    return analyze_skill_demand(jobs, candidate_skills, custom_skills)


def add_skill_to_master_cv(skill: str, german: str = "") -> bool:
    """Add a skill you confirmed to your CV skills (the local profile Hirondesk uses for matching, CVs,
    cover letters and answers). The archived master CV file is not edited. Returns False if it was already there."""
    skill = " ".join(str(skill or "").split())[:120]
    if not skill:
        return False
    overrides = load_skill_overrides()
    if any(str(item.get("english") or "").casefold() == skill.casefold() for item in overrides["added"]):
        return False
    overrides["removed"] = [item for item in overrides["removed"] if item.casefold() != skill.casefold()]
    overrides["added"].append({"english": skill, "german": " ".join(str(german or "").split())[:120]})
    save_skill_overrides(overrides)
    return True


@st.dialog("Add this skill to your master CV")
def _skill_add_dialog(skill: str, postings: int) -> None:
    st.markdown(f"**{html_lib.escape(skill)}** is asked for in {postings} saved posting(s) but is not in your CV yet.")
    st.caption("Once added, Hirondesk uses it in matching, tailored CVs, cover letters and drafted answers for future applications. "
               "Your archived master CV file is not changed, and you can remove the skill again on the Candidate profile page.")
    german = st.text_input("German wording (optional)", key="skill_add_german", placeholder="Leave empty to use the same word")
    sure = st.checkbox("I confirm this is my skill and I can show it in an interview", key="skill_add_sure")
    if st.button(f"➕ Add {skill} to my master CV", type="primary", disabled=not sure, width="stretch", key="skill_add_confirm"):
        add_skill_to_master_cv(skill, german)
        for key in ("skill_add_german", "skill_add_sure"):
            st.session_state.pop(key, None)
        st.session_state["skill_added_notice"] = skill
        st.rerun()


def _skill_add_section(gap_rows: list[dict], added: list[dict]) -> None:
    """Skills postings ask for that your CV does not show: a plus adds the ones you know to your master CV."""
    st.markdown("### ➕ Add skills you know to your master CV")
    st.markdown('<div class="autopilot-section-note">These skills appear in your saved postings but not in your CV. If you already know one, '
                'press its plus: it is added to your CV skills and used in future applications.</div>', unsafe_allow_html=True)
    notice = st.session_state.pop("skill_added_notice", "")
    if notice:
        st.success(f"{notice} is now in your master CV skills and will be used in future applications.")
    added_names = {str(item.get("english") or "").casefold() for item in added}
    gap_rows = [row for row in gap_rows if row["skill"].casefold() not in added_names]
    if not gap_rows:
        st.info("Every skill your saved postings ask for is already in your CV.")
    else:
        show_all = len(gap_rows) <= 24 or st.toggle(f"Show all {len(gap_rows)} skills", key="skill_add_show_all")
        visible = gap_rows if show_all else gap_rows[:24]
        for start in range(0, len(visible), 4):
            columns = st.columns(4)
            for column, row in zip(columns, visible[start:start + 4]):
                if column.button(f"➕ {row['skill']} · {row['postings']}", key=_stable_widget_key("skill_add", row["skill"]), width="stretch",
                                 help=f"Asked for in {row['postings']} posting(s). Add it to your master CV if you know it."):
                    _skill_add_dialog(row["skill"], row["postings"])
        st.caption("The number is how many saved postings ask for the skill.")
    if added:
        with st.expander(f"Skills you added to your master CV · {len(added)}"):
            st.markdown("".join(f'<span class="autopilot-chip">{html_lib.escape(str(item.get("english") or ""))}</span>' for item in added),
                        unsafe_allow_html=True)
            undo = st.selectbox("Remove one again", [str(item.get("english") or "") for item in added], key="skill_add_undo_pick")
            if st.button("Remove from my master CV", key="skill_add_undo"):
                overrides = load_skill_overrides()
                overrides["added"] = [item for item in overrides["added"] if item.get("english") != undo]
                save_skill_overrides(overrides)
                st.rerun()


def _skill_intelligence_tab(jobs: list[dict]) -> None:
    _page_hero(
        "Market signals · personal growth",
        "Skill intelligence & learning lab",
        "Turn every saved job description into a clear view of employer demand, CV evidence, recurring gaps, and your own learning progress.",
    )
    evidence = load_candidate_evidence(PROJECT_ROOT)
    candidate_skills = evidence.get("skills", []) if evidence.get("available") else []
    learning = _load_skill_learning()

    if "skill_demand_scope" not in st.session_state:
        saved_scope = _load_local_settings().get("skill_demand_scope")
        st.session_state["skill_demand_scope"] = saved_scope if saved_scope in SCOPES else SCOPES[0]
    scope = st.radio(
        "Postings to compare",
        list(SCOPES),
        horizontal=True,
        key="skill_demand_scope",
        help="Remembered, and used by the gap heatmap in the Agentur für Arbeit report when you choose so there.",
    )
    settings = _load_local_settings()
    if settings.get("skill_demand_scope", SCOPES[0]) != scope:
        settings["skill_demand_scope"] = scope
        _save_local_settings(settings)
    selected_jobs = jobs_in_scope(jobs, scope)

    analysis = _cached_skill_demand(selected_jobs, candidate_skills, learning["custom_skills"])
    skill_rows = analysis["skills"]
    session_minutes: dict[str, int] = {}
    session_counts: dict[str, int] = {}
    for session in learning["sessions"]:
        skill = str(session.get("skill") or "")
        session_minutes[skill] = session_minutes.get(skill, 0) + int(session.get("minutes") or 0)
        session_counts[skill] = session_counts.get(skill, 0) + 1
    total_learning_minutes = sum(session_minutes.values())
    gap_rows = [row for row in skill_rows if row["postings"] and not row["has_cv_evidence"]]
    gap_rows.sort(key=lambda row: (row["postings"], row["mentions"], row["required_mentions"], row["skill"].casefold()), reverse=True)

    overview_metrics = st.columns(4)
    overview_metrics[0].metric("Postings in view", analysis["job_count"])
    overview_metrics[1].metric("With descriptions", analysis["jobs_with_descriptions"])
    overview_metrics[2].metric("Demand gaps", len(gap_rows), help="Skills mentioned in saved postings but not found as phrases in the selected CV")
    study_time = f"{total_learning_minutes // 60}h {total_learning_minutes % 60:02d}m" if total_learning_minutes >= 60 else f"{total_learning_minutes} min"
    overview_metrics[3].metric("Study time", study_time, delta=f"{len(learning['sessions'])} session(s)")

    st.caption("A posting is counted once in ‘Postings’; ‘Mentions’ counts literal occurrences in the job title and description. Repeated copies are deduplicated in the saved inventory.")
    if not evidence.get("available"):
        st.warning("Candidate CV evidence is unavailable. Demand counts still work, but CV coverage will show as unavailable.")
    if analysis["jobs_title_only"]:
        st.info(f"{analysis['jobs_title_only']} posting(s) have no saved description text. Their counts use the title only, so demand and gap suggestions may be incomplete. Save the full posting description when researching a role to improve these signals.")

    st.markdown("### Market pulse")
    top_demand = [row for row in skill_rows if row["postings"]][:3]
    focus_columns = st.columns(max(1, len(top_demand)))
    if top_demand:
        for column, row in zip(focus_columns, top_demand):
            with column:
                with st.container(border=True):
                    st.markdown(f"#### {html_lib.escape(row['skill'])}")
                    st.markdown(f'<div class="autopilot-stage-value">{row["postings"]}</div><div class="autopilot-stage-note">saved posting(s) · {row["mentions"]} literal mention(s)</div>', unsafe_allow_html=True)
                    st.caption("CV phrase found" if row["has_cv_evidence"] else "No phrase in selected CV")
    else:
        st.info("No catalogued skill phrases were found in the current postings. More detailed job descriptions will make this view more useful.")

    st.markdown("### High-demand skills to explore")
    st.markdown('<div class="autopilot-section-note">These suggestions combine repeated demand with no matching skill phrase in your selected CV. That is an evidence gap, not a claim that you lack the skill.</div>', unsafe_allow_html=True)
    if gap_rows:
        rec_columns = st.columns(min(3, len(gap_rows)))
        for column, row in zip(rec_columns, gap_rows[:3]):
            record = learning["skills"].get(row["skill"], {})
            with column:
                with st.container(border=True):
                    st.markdown(f"#### {html_lib.escape(row['skill'])}")
                    st.caption(row["category"])
                    st.markdown(f"**{row['postings']}** postings  ·  **{row['mentions']}** mentions")
                    if row["required_mentions"]:
                        st.caption(f"{row['required_mentions']} mention(s) appear near explicit requirement wording.")
                    if row["skill"].casefold() in {str(item.get("english") or "").casefold() for item in load_skill_overrides()["added"]}:
                        st.success("In your master CV")
                    elif st.button("➕ I know this · add to my master CV", key=_stable_widget_key("skill_add_card", row["skill"]), width="stretch"):
                        _skill_add_dialog(row["skill"], row["postings"])
                    if record.get("focus"):
                        st.success("On your focus plan")
                    elif st.button("Add to learning focus", key=_stable_widget_key("focus_skill", row["skill"]), width="stretch"):
                        record.update({"status": "Learning", "focus": True, "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
                        learning["skills"][row["skill"]] = record
                        _save_skill_learning(learning)
                        st.rerun()
    else:
        st.info("No repeated demand gaps surfaced in this posting set. If the descriptions are complete, you can still add a skill to track manually below.")

    _skill_add_section(gap_rows, load_skill_overrides()["added"])

    st.markdown("### Gap heatmap")
    st.markdown('<div class="autopilot-section-note">Every catalogued skill found in these postings, grouped by area. Colour shows CV evidence, intensity shows how many postings ask for it. Dashed cells are your highest-leverage learning targets.</div>', unsafe_allow_html=True)
    heat_groups = heatmap_groups(skill_rows)
    with st.container(border=True):
        st.markdown(ui.heatmap_html(heat_groups, analysis["job_count"]), unsafe_allow_html=True)
    if gap_rows:
        plan_rows = []
        for row in gap_rows[:8]:
            share = row["postings"] / max(1, analysis["job_count"])
            priority = "High" if share >= 0.25 or row["required_mentions"] >= 3 else "Medium" if share >= 0.1 else "Low"
            plan_rows.append({
                "Skill": row["skill"],
                "Area": row["category"],
                "Postings": row["postings"],
                "Share of postings": round(share * 100),
                "Required mentions": row["required_mentions"],
                "Priority": priority,
                "Learning status": learning["skills"].get(row["skill"], {}).get("status", "Not started"),
            })
        st.markdown("**Prioritised learning plan**")
        st.dataframe(
            plan_rows,
            hide_index=True,
            width="stretch",
            column_config={"Share of postings": st.column_config.ProgressColumn("Share of postings", min_value=0, max_value=100, format="%d%%")},
        )
        st.caption("Priority: High when ≥25% of postings or ≥3 required mentions ask for it. Add a skill to your focus plan above, then log sessions below. Only add it to your CV once you can evidence it.")

    st.markdown("### Skill demand by saved posting")
    filter_cols = st.columns([1.3, 1, 1])
    categories = ["All groups"] + list(SKILL_GROUPS) + ["Selected CV phrase", "Custom watchlist"]
    selected_group = filter_cols[0].selectbox("Skill group", categories, key="skill_demand_group")
    include_zero = filter_cols[1].checkbox("Include zero-mention skills", value=False, key="skill_include_zero")
    gaps_only = filter_cols[2].checkbox("Only show no-CV-evidence", value=False, key="skill_gaps_only")
    visible_rows = [
        row for row in skill_rows
        if (selected_group == "All groups" or row["category"] == selected_group)
        and (include_zero or row["postings"] > 0)
        and (not gaps_only or not row["has_cv_evidence"])
    ]
    if visible_rows:
        st.dataframe([{
            "Skill": row["skill"],
            "Group": row["category"],
            "Postings": row["postings"],
            "Mentions": row["mentions"],
            "Required wording": row["required_mentions"],
            "CV phrase": "Found" if row["has_cv_evidence"] else ("Not found" if evidence.get("available") else "Unavailable"),
            "Learning stage": learning["skills"].get(row["skill"], {}).get("status", "Not tracked"),
            "Study minutes": session_minutes.get(row["skill"], 0),
        } for row in visible_rows], hide_index=True, width="stretch")
        st.caption("‘Required wording’ is a nearby text signal such as ‘required’, ‘essential’, or ‘must-have’; review the posting excerpt before treating it as a requirement.")
    else:
        st.info("No skills match those filters yet. Include zero-mention skills or broaden the posting scope.")

    if visible_rows:
        selected_skill = st.selectbox("Inspect this skill across individual roles", [row["skill"] for row in visible_rows], key="skill_job_evidence")
        selected_record = next((row for row in visible_rows if row["skill"] == selected_skill), None)
        if selected_record:
            st.markdown(f"#### {html_lib.escape(selected_skill)} · job-by-job evidence")
            st.caption(f"{selected_record['postings']} unique posting(s) · {selected_record['mentions']} title and description mention(s)")
            if selected_record["posting_details"]:
                for detail in selected_record["posting_details"]:
                    with st.container(border=True):
                        role_col, title_col, description_col, priority_col = st.columns([3, 1, 1, 1.25])
                        role_col.markdown(f'<div class="autopilot-card-title">{html_lib.escape(str(detail["title"]))}</div>', unsafe_allow_html=True)
                        role_col.markdown(f'<div class="autopilot-card-meta">{html_lib.escape(str(detail["company"]))} · {html_lib.escape(str(detail["location"]))}</div>', unsafe_allow_html=True)
                        role_col.caption(STATUS_LABELS.get(str(detail["status"]), str(detail["status"])))
                        title_col.metric("Title", detail["title_mentions"])
                        description_col.metric("Description", detail["description_mentions"])
                        priority_col.metric("Required wording", detail["required_mentions"])
                        if detail["snippets"]:
                            st.text("Posting excerpts: " + " · ".join(detail["snippets"]))
                        if str(detail["url"]).startswith(("https://", "http://")):
                            st.link_button("Open original posting ↗", detail["url"])
            else:
                st.caption("No saved posting contains this skill yet.")

    st.markdown("### Your learning plan")
    st.caption("Set these stages yourself. CV evidence, personal knowledge, and learning progress are tracked separately.")
    skill_options = [row["skill"] for row in skill_rows]
    if not skill_options:
        skill_options = list(SKILL_ALIASES)

    learning_col, session_col = st.columns(2, gap="large")
    with learning_col:
        with st.container(border=True):
            st.markdown("#### Set a skill goal")
            with st.form("save_skill_learning_goal"):
                goal_skill = st.selectbox("Skill", skill_options, key="learning_goal_skill")
                existing_goal = learning["skills"].get(goal_skill, {})
                saved_stage = existing_goal.get("status", "Not started")
                stage_index = LEARNING_STAGES.index(saved_stage) if saved_stage in LEARNING_STAGES else 0
                stage_value = st.selectbox("My learning stage", LEARNING_STAGES, index=stage_index, key="learning_goal_stage")
                goal_text = st.text_input("Next practice goal", value=str(existing_goal.get("goal") or ""), placeholder="e.g. Build a small spatial ETL workflow", key="learning_goal_text")
                resource_url = st.text_input("Course or learning resource URL", value=str(existing_goal.get("resource_url") or ""), placeholder="https://…", key="learning_goal_resource")
                proof_url = st.text_input("Portfolio or practice evidence URL", value=str(existing_goal.get("proof_url") or ""), placeholder="https://…", key="learning_goal_proof")
                on_focus = st.checkbox("Keep this in my focus list", value=bool(existing_goal.get("focus")), key="learning_goal_focus")
                save_goal = st.form_submit_button("Save skill plan", type="primary", width="stretch")
            if save_goal:
                invalid_url = next((value for value in (resource_url.strip(), proof_url.strip()) if value and (urlsplit(value).scheme not in {"https", "http"} or not urlsplit(value).hostname)), "")
                if invalid_url:
                    st.error("Learning and evidence links need a valid HTTP or HTTPS address.")
                else:
                    learning["skills"][goal_skill] = {
                        **learning["skills"].get(goal_skill, {}),
                        "status": stage_value,
                        "goal": goal_text.strip(),
                        "resource_url": resource_url.strip(),
                        "proof_url": proof_url.strip(),
                        "focus": on_focus,
                        "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    }
                    _save_skill_learning(learning)
                    st.success(f"Saved your {goal_skill} learning plan on this computer.")
                    st.rerun()
    with session_col:
        with st.container(border=True):
            st.markdown("#### Log a study session")
            with st.form("log_skill_learning_session"):
                session_skill = st.selectbox("Skill practiced", skill_options, key="learning_session_skill")
                session_date = st.date_input("Date", value=date.today(), key="learning_session_date")
                minutes = st.number_input("Minutes", min_value=5, max_value=720, value=30, step=15, key="learning_session_minutes")
                topic = st.text_input("What did you study or build?", placeholder="A small project, lesson, or exercise", key="learning_session_topic")
                session_url = st.text_input("Optional resource or artifact link", placeholder="https://…", key="learning_session_url")
                log_session = st.form_submit_button("Log learning", type="primary", width="stretch")
            if log_session:
                parsed = urlsplit(session_url.strip()) if session_url.strip() else None
                if not topic.strip():
                    st.error("Add a short note about what you practiced or built.")
                elif parsed and (parsed.scheme not in {"https", "http"} or not parsed.hostname):
                    st.error("The session link needs a valid HTTP or HTTPS address.")
                else:
                    learning["sessions"].append({
                        "skill": session_skill,
                        "date": session_date.isoformat(),
                        "minutes": int(minutes),
                        "topic": topic.strip(),
                        "url": session_url.strip(),
                        "logged_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    })
                    existing_goal = learning["skills"].get(session_skill, {})
                    if not existing_goal.get("status") or existing_goal.get("status") == "Not started":
                        existing_goal["status"] = "Learning"
                    existing_goal["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
                    learning["skills"][session_skill] = existing_goal
                    _save_skill_learning(learning)
                    st.success(f"Logged {int(minutes)} minutes for {session_skill}.")
                    st.rerun()

    tracked = [
        {"Skill": skill, "Stage": record.get("status", "Not started"), "Focus": "Yes" if record.get("focus") else "", "Study minutes": session_minutes.get(skill, 0), "Sessions": session_counts.get(skill, 0), "Next goal": record.get("goal", ""), "Portfolio proof": record.get("proof_url", "")}
        for skill, record in learning["skills"].items()
    ]
    if tracked:
        st.markdown("#### Tracked skills")
        st.dataframe(sorted(tracked, key=lambda row: (row["Focus"] != "Yes", row["Study minutes"]), reverse=True), hide_index=True, width="stretch")

    recent_sessions = sorted(learning["sessions"], key=lambda item: (str(item.get("date") or ""), str(item.get("logged_at") or "")), reverse=True)[:10]
    if recent_sessions:
        st.markdown("#### Recent learning activity")
        st.dataframe([{
            "Date": item.get("date", ""),
            "Skill": item.get("skill", ""),
            "Minutes": item.get("minutes", 0),
            "Practice note": item.get("topic", ""),
            "Resource / artifact": item.get("url", ""),
        } for item in recent_sessions], hide_index=True, width="stretch")

    with st.expander("Add a skill to watch"):
        st.caption("Add any skill or tool missing from the vocabulary, in any profession. Alias phrases are counted as one skill.")
        with st.form("add_custom_skill_watch"):
            custom_name = st.text_input("Skill name", placeholder="e.g. Salesforce")
            custom_aliases = st.text_input("Other names or aliases", placeholder="Optional alternate names, separated by commas")
            custom_group = st.selectbox("Group", list(SKILL_GROUPS) + ["Custom watchlist"], key="custom_skill_group")
            add_custom = st.form_submit_button("Add to skill vocabulary")
        if add_custom:
            name = custom_name.strip()
            existing_names = {row["skill"].casefold() for row in skill_rows}
            if not name:
                st.error("Enter a skill name.")
            elif name.casefold() in existing_names:
                st.warning("That skill is already in the vocabulary.")
            else:
                aliases = [name] + [value.strip() for value in custom_aliases.split(",") if value.strip()]
                learning["custom_skills"].append({"name": name, "aliases": list(dict.fromkeys(aliases)), "category": custom_group})
                _save_skill_learning(learning)
                st.success(f"Added {name} to the local skill vocabulary.")
                st.rerun()

    st.caption("All learning notes and links stay in the local Hirondesk data folder. No CV text or learning log is sent to Reactive Resume or anywhere else.")
