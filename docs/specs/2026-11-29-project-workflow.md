# GRIDFORM Connect 0.6 — Project workflow (spec)

Status: agreed with the user on 2026-11-29 (clickable demo: Projects overview + Workspace).
Scope of the first release: SimBench **village** (today, 2024, 2034). The five-house demo and the city
networks are selectable and run on the same code, but are only spot-checked.

## 1. Goal

One saved **project** carries a grid study from the first check to the final report:
original grid → its problems → repairs → requests → their problems → decisions → report.
Every step is saved as it happens; nothing is lost by navigating; nothing is saved by accident.
All existing analysis stays: Why, Fixes, Cost comparison, Rules (VDE-AR-N 4105/4100), Day (24 h, §14a,
battery), Evidence, scenario and load buttons, 3D map, PDF/Excel.

## 2. Words

- **Project**: owner, name, network, load assumption, and an ordered list of versions.
- **Version**: an immutable snapshot of the project state, numbered 0, 1, 2…, with a one-line note
  ("Starting grid: tap +1 step"). The newest is *current*. Older versions open read-only.
- **State** (what a version holds):
  - `network_id`, `assumption` (`"default"` = the network's sweep; `"stress"` = load 0.7–1.0, 4 samples)
  - `repairs`: list of `Measure` (existing kinds: `tap_step`, `transformer_size`, `parallel_cable`),
    each with `reason` (`"grid"` = fixes a problem the grid had with zero requests, `"requests"`)
  - `requests`: list of connection requests (`id`, `kind`, `bus_id`, `p_kw`)
  - `decisions`: map request id → `{key: as_is|limit_power|dim_14a|reject, kw}`
  - `steps`: the ordered plan the user sees (derived on save from the action, see §4)
  - `finalized`: bool
- **Draft**: changes in the browser that are not a version yet. Shown with a dashed yellow bar.
- **Preview**: looking at one option on the map. Never saved. Yellow bar with "Use this fix".

## 3. The order of work (the left "plan" list)

| Step | Kind | Created by |
|---|---|---|
| 0 | Original grid | project creation (automatic grid-health check, zero requests) |
| n | Grid repair | "Use this fix" on a grid-health option |
| n | Requests added | upload / add / demo requests (then "Check all together") |
| n | Repair or decision | "Use this fix" on a request problem, or a decision (limit, dim, reject) |
| last | Final | "Finalize project" → report and file |

Rules:
1. **Grid health first.** Requests can be added before the grid is clean, but the screen says so and
   the report lists the grid problems separately.
2. **Blame only what changed.** A request check compares against the grid *with the project's repairs
   and without the requests*. Each problem is `new`, `worse` (same element, margin lower by more than
   0.05 pp voltage or 0.05 % loading) or `existing`. Only `new` and `worse` fail a request.
3. **Numbers near a limit show 4 decimals** in p.u. (0.8986), loading 1 decimal. Pass/fail is decided on
   the unrounded value.

## 4. Saving

- Every action that changes the state creates a version **immediately** on the server (autosave):
  create project, use a fix, add/remove requests, a decision, undo, restore, finalize.
- Undo = restore the previous version as a new version (history is never rewritten).
- "Open version n" shows it read-only; "Continue from here" makes it the current state as a new version.
- Top bar shows `Saved · version N`, or `Preview, not saved` / `1 change not saved` in yellow.
- Results are cached on the server by a hash of (network, assumption, repairs, requests, decisions);
  a restart does not lose them (SQLite table `results`).

## 5. Files

- **Project file** `<name>.gridform.json`: `{format: "gridform-project", version: 1, project, versions[],
  app_version}`. Import creates a new project owned by the importer; the file is validated with the same
  models as the API.
- **Report PDF** for the whole project: cover (network, assumption, date, version), the plan in order with
  before/after numbers and cost per step, the request table with decisions, total cost, assumptions and
  study hashes. English and German.
- **Results .xlsx**: one sheet per step's numbers, one with requests and decisions.

## 6. API (all under accounts; owner = signed-in user)

| Method | Path | Does |
|---|---|---|
| GET | `/api/grid-projects` | list: id, name, network, version, updated, request count, total cost |
| POST | `/api/grid-projects` | create `{name, network_id, assumption}` → version 0 |
| GET | `/api/grid-projects/{id}` | current state + version list |
| GET | `/api/grid-projects/{id}/versions/{n}` | one version |
| POST | `/api/grid-projects/{id}/versions` | `{base: n, note, state}` → new version; 409 if base is not current |
| POST | `/api/grid-projects/{id}/restore/{n}` | copy version n as a new version |
| DELETE | `/api/grid-projects/{id}` | delete |
| GET | `/api/grid-projects/{id}/export` | project file |
| POST | `/api/grid-projects/import` | project file → new project |
| POST | `/api/grid-health` | `{network_id, assumption, repairs}` → problems with zero requests + repair options |
| POST | `/api/grid-check` | `{network_id, assumption, repairs, requests, decisions}` → per-case results, problems tagged new/worse/existing |

Request fixes, cost comparison, Rules, Day and Evidence keep their existing endpoints, called with the
project's repairs as `applied` and accepted requests as `existing`.

### Grid-health repair options

Candidates, each run as one full set of studies (all cases × samples) with zero requests:
tap ±1 step (if the transformer has a tap changer), the next transformer sizes (standard kVA list), and
a second cable on the worst overloaded or worst-voltage path. Each option returns `holds`, worst values
(Vmin, Vmax, max cable %, transformer %), worst margin, cost (from `reinforce.COSTS`) and study hash.
Sorted: holds first, then cost. Combinations are tried only if no single option holds (at most 2 measures).

## 7. Screens

1. **Projects**: saved projects (name, network, version, updated, cost), demo projects (copy on open),
   New project, Open project file.
2. **New project**: name; network (Village today / 2024 / 2034, City today / 2024 / 2034, Five-house
   demo); load assumption (default or stress test) with the sentence "This choice changes the answer";
   Create → opens the workspace and runs grid health.
3. **Workspace**: header (back, name, assumption chip, version picker, save state, Download ▾,
   Finalize); left: the plan in order + "Add request", "Add repair"; centre: the existing 3D map with
   scenario/load/layers and Before/After this step; right: step title, "What to do" line, tabs
   Why · Fixes · Cost · Rules · Day · Evidence; bottom: draft bar when there is a draft.
4. **Finalize**: summary table (before/after per step, total cost), Download report / project file /
   Excel. A finalized project opens read-only until "Reopen" (which makes a new version).

## 8. Quality gates

- Every API route has tests (create, version conflict 409, restore, export → import round trip,
  other user cannot read, invalid state rejected).
- Grid health on the village today (stress) finds the low voltage at the far end of feeder 1 and an
  option that holds; the numbers are pinned in a test.
- Delta rule pinned: a grid with an existing violation plus a 0 kW request reports 0 new problems.
- One browser check walks the whole flow: create → health → use fix → reload (still there) → add demo
  requests → check → use fix → finalize → download report and project file → import it.
- No horizontal overflow at 390 px and 1280 px. All new text in English and German.

## 9. Phases

- **A** backend: project store with versions + API; grid health + repair options; delta-only check.
- **B** workspace UI on the existing app code (map, tabs), projects page, new-project page, drafts.
- **C** finalize, project report PDF, Excel, demo projects.
- **D** fresh review, browser walk-through, full test run, release 0.6.0 zip.
