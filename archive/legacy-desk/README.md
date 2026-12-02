# The legacy desk (archived in GRIDFORM Connect 0.7.1)

This folder keeps a copy of the "legacy desk": the first way of working in GRIDFORM Connect, before grid
projects. It is **not packaged, not imported and not tested**. Nothing under `src/` may import from here.

The git tag **`legacy-desk-0.7`** marks the last commit with every piece below still in place and working.
To run the old desk, check out that tag (`git checkout legacy-desk-0.7`) and start the server as usual.

## What the legacy desk was

One browser page with its own navigation and its own data, beside the project workspace:

- **Network picker** in the header (village, city, 2024/2034 scenarios, training street, imported networks).
- **① Requests**: a request list (sample file, uploaded CSV/Excel, or quick checks from the Capacity map) checked
  "Each alone", in "Arrival order" or with "Auto-resolve". Each request opened the request panel (Why, Fixes, Cost,
  Rules, Day, Evidence) and could be decided one by one. Decisions lived in the browser
  (`localStorage` key `gridform-decisions:<network>:<hash>`).
- **② Plan**: all requests planned together, feeder by feeder (`/api/plan/solve`, `/api/plan/solve-area`), checked
  jointly (`/api/plan/check`), with a cost sensitivity (`/api/plan/sensitivity`) and a growth "future-proof" check
  (`/api/growth/future-proof`). The plan lived in the browser too (`gridform-plan:<network>:<hash>`).
- **③ Report**: the plan as a PDF (`/api/plan/report/pdf`) and the request list as Excel (`/api/export/xlsx`).
- **File menu**: upload requests, sample file, Excel export, import a network.
- **More menu**: Capacity map, Grid data, Research (growth scenarios, `/api/growth/scenarios`), Reference circuit,
  Learn (a bilingual tutorial), Planning Studio, and "Leave project".
- **Planning Studio** (`studio.html`): a separate page that queued one charging case as a background job
  (`/api/planning-cases*`, tables `case_*` via `case_jobs.py`), with review, decision and a German PDF.
- **Old account projects**: "Save project / My projects" in the account menu saved the desk's request list,
  plan and decisions as one JSON blob (`/api/projects*`, table `projects` in `accounts.py`).
- **Standalone old pages**: `legacy.html` + `app.js` (single study form on `/api/studies`) and `classic.html`
  (the milestone-3 page).

## Why it was removed

The app had two workflows with two separate sets of data. The More menu switched out of a project into the desk,
so stale desk data (for example "Plan does not hold" from an old browser-stored plan) appeared next to a project
that had nothing to do with it. Since 0.7.1 there is one workflow: Projects. See
`docs/specs/2026-12-01-one-workflow-cleanup.md`.

The project request panel still uses the shared request-panel code (`gf-app.js` `rightRequests`, `gf-checks.js`,
`gf-decisions.js`); only the desk-only paths were removed from those files.

## What each archived file is

Paths mirror the repository. Files marked *(original)* are still in the repository in a shorter form: the copy
here is the full file as it was at `legacy-desk-0.7`, for reference.

### Front end (`src/gridform/web/`)

| File | What it did |
| --- | --- |
| `gf-plan.js` | Plan and Report steps: joint plan, area plan, edits, history, sensitivity, plan PDF. |
| `gf-learn.js` | Learn lab content: chapters, glossary, quiz, interview answers (English with German). |
| `gf-research.js` | Research view: growth scenarios per adoption level. |
| `gf-form.js` | The desk's editable request list and "New request" form (rows re-uploaded as CSV). |
| `studio.html`, `studio.js`, `studio.css` | Planning Studio page. |
| `legacy.html`, `app.js`, `styles.css` | The first single-study page on `/api/studies`. |
| `classic.html` | The milestone-3 page (3D, table, explain). |
| `index.html` *(original)* | Header with network picker, ①②③ steps, File and More menus. |
| `gf-app.js` *(original)* | Desk modes `requests`, `plan`, `report`, `learn`, `research`; File menu; quick checks; Excel export. |
| `gf-account.js` *(original)* | "Save project", "Save as new…", "My projects" for desk state. |
| `gf-decisions.js` *(original)* | Browser-stored decisions, progress, next open request, undo, plan status model. |
| `gf-checks.js`, `gf-project.js`, `gf.css` *(original)* | Small desk references (mode checks, "Continue without an account", desk styles). |
| `gf-de-app.js`, `gf-de-modules.js` *(original)* | German texts, including the desk's. |

### Server (`src/gridform/`)

| File | What it did |
| --- | --- |
| `case_jobs.py`, `planning_case.py` | Planning Studio background jobs and the charging-case study. |
| `growth.py` | Growth scenarios and the future-proof check of a plan. |
| `report.py` | Excel export of a desk request list. |
| `api.py` *(original)* | Routes `/api/batch/sample`, `/api/plan/*`, `/api/growth/*`, `/api/export/xlsx`, `/api/projects*`, `/api/planning-cases*`. |
| `planner.py` *(original)* | Also had `solve_area`, `check`, `compare`, `sensitivity`, `feeders` for the Plan step. |
| `report_pdf.py` *(original)* | Also had `build_area` (plan PDF) and `build_case` (Studio PDF). |
| `accounts.py` *(original)* | Also had the `projects` table for old account projects. |

### Tests (`tests/`)

| File | What it covered |
| --- | --- |
| `test_growth.py` | Growth scenarios and future-proof check. |
| `test_planner_area.py`, `test_report_area.py` | Area plan and its PDF. |
| `test_planning_case.py`, `test_report_case.py` | Planning Studio jobs and their PDF. |
| `test_planner.py` *(original)* | Also the plan routes, `check`, `compare` and `sensitivity`. |
| `test_projects.py` *(original)* | Also old account projects (`/api/projects*`). |
| `test_batch.py`, `test_networks_day_validation.py` *(original)* | Also `/api/batch/sample`. |
| `test_queue_import_export.py` *(original)* | Also the Excel export. |

### Browser checks (`scripts/`)

Every script below drove the desk (network picker, ①②③, File menu, desk request list, Plan, Studio):
`check_ui_decide.py`, `check_ui_research.py`, `check_ui_account.py`, `check_ui_area.py`, `check_ui_plan.py`,
`check_ui_proposals.py`, `check_ui_studio.py`, `check_ui_restore.py`, `check_ui_scenario.py`, `check_ui_speed.py`,
`check_ui_devices.py`, `check_ui_integrate.py`, `check_ui_checks.py`, `check_ui_reference.py`,
`readme_screenshots.py`. `check_i18n.py`, `check_i18n_app.py` and `check_ui_project.py` *(original)* had desk parts
that were removed from the live copies.
