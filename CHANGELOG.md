# Changelog

Notable project changes are recorded here. Each version is published as a GitHub release; installed copies show these notes under "What's new".

## Unreleased

- **Fixed** drafting stopping with "Choose the language for …" when a posting's stored text is short. A short text that is clearly English or German (or states its language) now decides, and when the language is still unsure the role is drafted in English: its Language cell is shaded and a small note under the table says so, and German can still be chosen.
- **Added** a Postings reviewed section (Geprüfte Stellenangebote) to the Agentur für Arbeit report in Reports & salary: the roles you decided on in the Discover jobs master list during the period, with the date, employer, position, place, source and your decision.
- **Added** 👎 Not appropriate on the Discover jobs master list: the roles you mark move to a Not appropriate section below the list and stay there when a later scan finds them again, also after 🧹 Clear list (↩ Move back up undoes it). New roles from the latest run now come first. Each decision on a master-list role (not appropriate, added to the pipeline, shortlisted, saved for later) is recorded with its date.
- **Fixed** the search criteria being hard to find in Discover jobs: the job-family picker is shown on the page instead of inside a closed box (creating or deleting families is in the box below it), you can type your own search phrase right there with ✏️ Add your own search phrase (it starts ticked), and the phrase list says how many phrases are ticked and opens by itself when none is.
- **Added** a search queue and a master list in Discover jobs. ➕ Add to queue saves the current search (phrases and skills, places, work mode, sources); ▶ Run queue searches them all, one after another. Every search, queued or not, adds its roles to one master list that stays between sessions: duplicates are merged, each role shows which searches found it and 🆕 marks the ones new in the latest run. Roles you already track or applied to are listed apart, below, instead of being hidden; 🧹 Clear list starts afresh.
- **Added** five more job sources in Discover jobs, under More public sources: the Bundesagentur für Arbeit (Germany's official job board, searched around each German place you choose), GermanTechJobs, job-room.ch (the Swiss public employment service, searched by canton), SwissDevJobs and ICTjobs.ch. They start unticked; tick the ones you want and they are searched with your other sources, also in the queue.
- **Added** seven Europe and remote job sources under More public sources in Discover jobs: EURES (the EU job portal, which covers Luxembourg), Workable job search and JobTech (Sweden), and the remote boards Himalayas, Jobicy, RemoteOK and Working Nomads. They start unticked.
- **Added** scheduled queue runs in Discover jobs: under the search queue, ⏰ Run the queue on a schedule picks the days and the time, and Hirondesk runs the queue then, also while the dashboard is closed (macOS and Windows). New roles join the master list with 🆕, and the page shows when a scheduled run is still searching. `hirondesk discover run-queue` runs the queue from Terminal. Off until you turn it on.
- **Added** "How to search" in Discover jobs: next to All phrases together, **Each place and each phrase separately** searches every city, region or country you chose with every phrase on its own, and a table shows what each combination returned (found, new). Every phrase is covered within the sources' limits: HiringCafe gets at most 5 searches in a row and EnglishJobs.de at most 12, with a 60-second pause between blocks. Queued and scheduled searches keep the mode they were added with.
- **Fixed** CVs and motivation letters for German postings being drafted in English when Hirondesk only had a job board's short English summary (EnglishJobs.de, for example). A summary this short no longer decides the language: the draft queue asks you to pick English or German for those roles, and the single-role page says the detected language may be wrong.
- **Changed** the installer stops right away on macOS older than 12, with a clear message, instead of failing after a long download and build.
- **Added** a report for the Agentur für Arbeit in Reports & salary: key figures (response and interview rate, applications per week, applications without a reply for over 30 days, typical days to a reply) and charts (applications per month, where all applications stand, applications per week, applications by source, time to a reply) first, then the overall applications and the summary of the period, then the interviews, applications and rejections of the last N days, chosen months or a date range. Each application counts once, even when it was recorded twice or the role was saved twice. Language, details, sections, columns and notes can be customised, every row can be reviewed and edited, and the report downloads as PDF or Word. In the list of applications, those of the last 30 days and rejected ones each have their own shade, and those with no reply for over 30 days carry a small ghost.
- **Added** CSV export in Reports & salary: a short table of just the positions and their key facts, every saved role with all fields, and every application. The report's own table of positions can also be downloaded as CSV.
- **Fixed** Apply now stopping on a slow answer. When the Autopilot Chrome window does not answer in time, Hirondesk checks it and waits longer once, and the error now gives the reason. A Reactive Resume read that times out is tried once more; if the Applications list still does not answer, earlier applications are checked against the records on this computer and the application opens. The AI brief no longer lists posting requirements (a certificate, a security check) as questions you must answer before applying.
- **Added** a dated history of status changes, so reports show when a rejection or interview happened.
- **Added** the number of interviews you had, set on every role card (🎤 Interview) or in the Job overview list: click ✏️ next to 🎤 Interviews had to set how many interviews you had with that company and the date and stage of each; the list shows the count and the dates. Every interview round now counts in Reports & salary and in the report, with a chart of interviews per month on the page and in the report.
- **Added** the gap heatmap from Skill intelligence to the report, with a short note on how to read it: each tile is a skill the saved postings ask for, green when your CV shows it, red and dashed when it does not, and stronger colours for skills more postings ask for. Choose whether it uses the roles picked on the Skill intelligence page (all, reviewed and later, or shortlist and later; now remembered) or all saved roles.
- **Changed** the gap heatmap in the Agentur für Arbeit report now comes with context: how many of the skills in demand your CV shows, the ones asked for most (shown and still missing, with their share of postings), the training under way from the Skill intelligence learning lab with its study time, and, under the map, how to read it and what it is based on. It now sits right after the interviews, above the applications of the period.
- **Added** progress bars for longer tasks, so you can see that something is happening: the Discover job scan and page reading show the step they are on and the time left, each draft in the draft queue shows the time so far and an estimate based on how long your last drafts took, and a live Apply now session shows which role of how many it is on. Estimates come from timings kept in your private data folder.
- **Added** a plus on Skill intelligence for every skill your saved postings ask for that your CV does not show: after you confirm, the skill joins the CV skills Hirondesk uses for matching, tailored CVs, cover letters and drafted answers (the archived master CV file is not changed), and you can remove it again.
- **Fixed** starting an application for a role whose CV and letter you approved straight from Discover: approving them now shortlists the role and marks it ready, instead of failing with "Move this role to Shortlist or Prepare". A role approved earlier, or set to "Saved in RxResume" by a Reactive Resume sync, is shortlisted when its application starts.
- **Added** a way to remove failed roles from the draft queue: a 🗑 button on each failed, cancelled or paused role, and Remove failed for all failed roles at once. The jobs stay in your tracker and can be queued again.
- **Fixed** sharing questions with the community stopping with "A selected question is blank or too short": blank or too-short questions are no longer offered for sharing, and any that slip into a selection are left out.
- **Fixed** the report's summary of the period showing more rejections than the overall total: a role saved twice, or rejected without a recorded application, no longer counts in the period either.
- **Changed** Run Python scan in Discover jobs searches the ticked phrases one after another, in the order shown, and lists the roles below as each phrase finds them, with duplicates merged. A summary shows what each phrase found and how many were new. Stopping or leaving the page keeps the roles found so far. Sources keep their per-scan limits, and company boards and feeds are still read once.
- **Fixed** Job overview counting roles saved for later in its figures: Positions in view, Active and Rejected leave them out, and a new Saved for later figure shows how many there are.
- **Fixed** browser-assisted applications on macOS 13, where Playwright cannot install its Chromium: the installer now says to install Google Chrome, which Hirondesk then uses, and when Chrome is missing the app no longer suggests the built-in test browser that cannot run there (#3).
- **Added** permanent deletion in the Answer library: delete questions with their answers and translations, and application forms and the community never add that wording again (can be undone with "Allow deleted questions to come back"). Questions shorter than 5 characters are deleted automatically unless they have an approved answer, unticked questions can be marked "never share", and the translation queue now translates paired rows into English as well as German.
- **Fixed** Apply now showing "Session ended unexpectedly" on a new installation, before any application session was started.
- **Added** 🗑 Remove these drafts in Review and approve, for drafts that did not work out. The role leaves the list; its drafts move to a discarded folder in the role's workspace and nothing is deleted. Approved PDFs stay, and Re-draft this role still works.
- **Added** 🗑 Clear failed runs on Apply now, and 🗑 Clear this run on each role, to forget runs that stopped, failed, were skipped or paused. The roles, their documents and tracker entries stay; runs that may have been submitted are kept.

## 0.2.4 — 2026-12-09

- **Fixed** pages opening in the middle: a page you open now starts at its top.
- **Changed** updates are faster: dependencies are reinstalled only when they change, not for every new version (the first update after this one still reinstalls them once).

## 0.2.3 — 2026-12-09

- **Changed** the bottom of the sidebar: the version, Check for updates and Quit are centred.
- **Added** the swallow icon to start Hirondesk: on macOS the installer creates **Hirondesk.app**, which runs Hirondesk without a Terminal window, keeps the swallow in the Dock while it runs and stops it when you quit it from the Dock; on Windows it can add a Desktop shortcut with the icon; on Linux, an applications menu entry.

## 0.2.2 — 2026-12-07

- **Changed** the sidebar logo: larger and centred.
- **Fixed** Discover jobs crashing (duplicate key `scan_term_…`) when two chosen job families list the same title in a different case, such as "Data Scientist" and "Data scientist".
- **Changed** job families: only titles in English and the languages of the countries you are looking in are added (German for Germany and Austria, French for France…); every language when no country is chosen. Creating and deleting families moved under a "Manage job families" switch, so the list of families no longer looks like the selection.

## 0.2.1 — 2026-12-07

- **Added** the Hirondesk swallow logo: in the sidebar, as the browser tab icon and at the top of the README.
- **Smoother updates.** After you press **Update**, the page shows "Updating Hirondesk…" instead of Streamlit's "Connection error" box, then reloads by itself when the new version is ready: no second browser tab. Files of Hirondesk you changed by hand no longer stop the update: your versions are copied to `.application-autopilot/changed-by-hand/` and the new release replaces them (they are put back if the update fails). This applies to updates started from this version on.

## 0.2.0 — 2026-12-07

**ApplyPath is now Hirondesk.** Same app, same data: your settings, jobs and answers stay where they are.

- **Renamed** ApplyPath to **Hirondesk**: the app, the GitHub repository, the `hirondesk` command and the macOS launcher (`Hirondesk.command`). The `applypath` command, an existing `ApplyPath.command`, and `APPLYPATH_AI_API_KEY` / `APPLYPATH_COMMUNITY_*` in `.env` keep working. Your data folder and settings are unchanged.
- **Fixed** the Reactive Resume message that named the tracker key `ApplyPath job tracking`; the key is `Autopilot job tracking`.
- **Removed** the optional Cloudflare/Supabase cloud copy of job records, the `cloud sync` command and `doctor --retry-sync`. Reactive Resume sync no longer waits for a cloud copy. The Infrastructure page is now **System & sync**.
- **Fixed** the Answer library AI buttons: Claude Code is used automatically when installed, buttons say "AI" instead of "AI disabled", and a greyed-out button now explains how to switch AI on.
- **Added** a "free and runs on your computer" note at the top of the Command center, a short guide to switch on AI (Claude Code or a free local model) and an invitation to a free Reactive Resume account.
- **Added** a **Sync now** button in Discover jobs that brings in roles and stages changed in Reactive Resume (for example on a phone) and lists new roles and rejections.
- **Added** job families you can write yourself, remove with ✕ and restore, plus built-in families for Data Analytics, Data Engineering, AI Engineer, Data Science, Business Analyst and Business Intelligence.
- **Changed** Saved for later into a section of Discover jobs; roles saved for later leave every other list.
- **Changed** Rank & triage and Match & shortlist into one **Rank & shortlist** page with a list and a card view, and explained application angles and Positioning.
- **Changed** Pipeline and Application desk into one **Application desk** page (Board and Prepare & apply tabs). Old records without a posting link can be selected, confirmed and archived as rejected. Fixed the Claude Code batch choice, which never opened.
- **Changed** How it works into a section of the Command center.
- **Added** community question sharing: share question wording (never answers) and get approved community questions; a weekly GitHub Action adds approved questions to the next release.

## 0.1.2 — 2026-12-07

- Added import of job postings published as PDF files from a URL.
- Clarified deadline badges for jobs due today and tomorrow.
- Fixed search settings (role families, countries, places, work mode, phrases, sources) being undone by an older browser tab: settings are now saved when you change them, not whenever a tab shows different values.
- Removed the "Select all" row from the country list; pressing Enter could add every country.
- Added the version, **Check for updates** and **Quit** at the bottom of the sidebar.
- Launching ApplyPath while it already runs now reopens the page instead of starting a second copy.
- Copies installed from a release ZIP (without Git) now know their version and update with the **Update** button too: it downloads the release ZIPs from GitHub, stops if code files were changed by hand, and restores the previous version if anything fails.

## 0.1.1 — 2026-12-06

- Pasted job links stay in the import table while you edit it.
- Applications you confirmed by hand no longer appear in the uncertain queue.

## 0.1.0 — 2026-12-04

First public release.

- Added an optional daily check for new ApplyPath releases: a banner shows the new version with the notes of every release missed. Asked once, off unless accepted, and never in development copies.
- Added a one-click **Update** button: it switches the installed copy to the new release, reinstalls dependencies only when they changed, restarts ApplyPath and restores the previous version if anything fails. User data is not touched.
- Added a place picker for job searches: countries, then cities, regions or countries with translated names, a search radius per city, and a work mode (on-site, remote in my countries, remote from anywhere).
- Made ApplyPath start and pass its tests on Windows (file locks, process checks, background commands, UTF-8 console output).
- Prepared a public-facing ApplyPath project from the local job-search workspace.
- Added local Reactive Resume JSON import, reviewable candidate-profile controls, and editable job-search terms.
- Added optional, configurable Primary and Adjacent career-angle matching; it is off by default.
- Added public-data scanning, cross-platform CI, security and contribution guidance, and explicit network/AI processing disclosures.
- Documented that LinkedIn experience and skills are reviewed manually; ApplyPath does not import LinkedIn archives or access LinkedIn accounts.
