# Working on Hirondesk

Instructions for AI coding agents (Claude Code and others) and a summary for human contributors. Read it before any change. `CONTRIBUTING.md`, `docs/PROJECT_SPECIFICATION.md` and `NETWORK_BEHAVIOR.md` have the details.

## What Hirondesk is

A free, local-first workspace for one person's job search. Keep these promises in every change:

- **The user's data stays on their computer**, in `.application-autopilot/`. Nothing leaves it unless the user starts an action that needs it, and the app says what is sent (`NETWORK_BEHAVIOR.md`).
- **Never invent facts** about the user: no dates, skills, metrics, language levels or eligibility they did not supply. Generated text is a draft until the user approves it.
- **The user decides**: Hirondesk prepares, the user submits. Sharing with the community is opt-in, and answers are never shared.
- **Simple first.** The basic path must always work in a few clicks: find or add a job → mark it applied → track the reply. CV generation, assisted applying, ranking and reports are optional, and must never stand in the way of that path. Before adding a page, setting or step, ask whether an existing one can do the job.
- **The repository is public**: no real CVs, answers, application history, credentials, local paths or personal data, in code, tests, fixtures, screenshots, commits or PR texts.

## How we work with an AI agent

1. **Plan first, then wait for an explicit go.** Describe the change (files, approach, tests) and stop. Questions, remarks and partial feedback are not a go: wait until the person has given all their corrections and says to proceed.
2. **Surgical changes.** Every changed line must come from the request. No unrequested features, refactors, renames or reformatting. Suggest extras instead of doing them.
3. **Evidence before claims.** Never say tests pass, a bug is fixed or a page works without having run it in this session and shown the result. Say plainly what you could not check (Windows, macOS, a real browser).
4. **Reproduce a bug before fixing it**, ideally with a test that fails on the current code and passes with the fix.
5. **When something fails, test one hypothesis at a time.** No cascade of speculative fixes.
6. **Keep replies short** and in the language the person uses. Repository texts are in English.

## Git and pull requests

- **One branch per task**, created from an up-to-date `main`, named `fix/…`, `feat/…`, `docs/…`, `refactor/…` or `chore/…`.
- **Never** push to `main`, merge a pull request, merge branches into each other, or combine several tasks in one branch ("local/combined"). Humans merge, after review. If a branch falls behind, rebase it on `main` or use GitHub's **Update branch**.
- **Small, focused PRs**: one topic each. Moving code and changing behaviour go in separate PRs.
- **PR description**: the problem, what changed, how it was checked, what could not be checked. End with the "Generated with Claude Code" line when an agent wrote it. No links to AI sessions or chats.
- **Commit messages**: imperative, specific ("Stop the installer early on macOS older than 12"). An agent adds only a `Co-Authored-By` line.
- CI must be green on Ubuntu and Windows (macOS runners are often slow to start) before merging.

## Before opening a PR

```
.venv/bin/python -m pytest -q tests        # Windows: .venv\Scripts\python -m pytest -q tests
python tools/privacy_guard.py
.venv/bin/python -m pyflakes src/application_autopilot   # no new warnings
```

- User-visible change → a line under `## Unreleased` in `CHANGELOG.md`.
- Interface change → open the page in a real browser and check it; a screenshot helps the review.
- Files written by tools can lose their execute bit: `chmod +x install.sh run.sh` before committing.

## Code layout

- `src/application_autopilot/web.py`: startup, sidebar and navigation only. Streamlit runs it as a script: **no module may import `web.py`** (a test checks it).
- `views/`: one module per page. The folder is `views/`, not `pages/`: Streamlit would show a `pages/` folder next to the script as extra pages.
- `web_pages.py`: Command center and the other pages built around a `ctx` object.
- `web_common.py`, `web_jobs.py`, `web_job_cards.py`, `web_search.py`: helpers several pages share.
- Everything else (`db.py`, `sources.py`, `update.py`…): logic without Streamlit, tested directly.
- `zip_update.py` and `dependency_fingerprint.py` run as standalone scripts before the package is installed: standard library only.

## Pitfalls we have hit

- **Streamlit reruns the whole script on every click.** Keep state in `st.session_state`, save settings from `on_change` callbacks, and give every widget a unique key. Widget keys built from text must use the same normalisation as the list they come from (a case-sensitive list with case-blind keys crashed Discover jobs).
- **Streamlit reuses an iframe whose content did not change**: a script in `components.html` will not run again unless its content differs.
- **Streamlit keeps modules in memory**: after changing files, restart the dashboard before testing.
- **PowerShell**: `"$Tag: text"` is read as a drive-qualified variable and the whole script is rejected; write `"${Tag}: text"`.
- **Platforms**: Windows (PowerShell, CRLF, no `fcntl`, cp1252 console) and macOS 12 or later. Test both update paths (Git copy and ZIP copy) when touching `install.*`, `run.*`, `update.py`, `self_update.py` or `zip_update.py`.

## Releases

Releases reach users' computers through the Update button, so only the maintainers publish them. The version must match in `pyproject.toml`, `src/application_autopilot/__init__.py` and the top section of `CHANGELOG.md` (a test checks it). The version bump goes in the last PR of the release; then a `vX.Y.Z` tag and a GitHub release with the CHANGELOG notes (`GITHUB_RELEASE_CHECKLIST.md`).
