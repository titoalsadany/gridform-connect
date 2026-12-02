# One workflow: remove the legacy desk, tools inside the project (GRIDFORM 0.7.1)

Status: approved by Mohamed on 2026-12-01 ("remove it completely, but keep a copy in another folder"; tools "inside the project").

## Why
The review found two tools in one app: the project workspace, and a legacy desk (network picker, 1 Requests · 2 Plan · 3 Report, File menu, Planning Studio, old account "My projects", Learn tutorial) with its own data (S.batch, localStorage gridform-decisions/gridform-plan, server tables projects, case_*). More-menu tools switch out of the project into that desk, so stale legacy data ("Plan does not hold") appears next to a project.

## Decisions
1. **Archive, then remove.** Copy every legacy-only file to `archive/legacy-desk/` (not packaged, not imported, not tested) with a README that explains the old method and where each piece came from; git tag `legacy-desk-0.7` marks the last commit with it in place. Then delete the legacy front end, its server routes and modules that nothing else uses, and their tests.
2. **One navigation:** header = GRIDFORM · Projects · (in a project) the project bar · language · account. No network picker, no ①②③ tabs, no File menu, no "Leave project", no Planning Studio link.
3. **Tools inside the project** as workspace views next to the map: **Map** (default) · **Capacity** · **Grid data** · **Evidence**.
   - Capacity: hosting capacity per home. 0.7.1 shows it for the project's original grid and says so; making it use the project's repairs and decided requests is Phase 3 (research).
   - Grid data: the project's grid at the selected step, including its repairs (transformer after a swap, parallel cables) and downloads.
   - Evidence: reference circuit, PowerFactory comparison, validation table, how results are checked.
   - Research (growth scenarios) is rebuilt in Phase 3 inside the project; the old page is archived.
4. **Request list tells the current truth:** each request shows its status at its decided power ("Limited to 20.8 kW · fits together"); "Asked 25 kW alone: does not fit" moves to the request detail. No text sends the user to a legacy page.
5. Request detail tabs (Why, Fixes, Cost, Rules, Day, Evidence) stay; they keep using the shared request-panel code.

## Acceptance
- No route, button or string leads to a legacy mode (grep + browser check: every visible button in every view keeps `body.in-project` or the Projects list).
- Archive folder holds every removed file; nothing under src imports archive.
- Full suite and browser checks green (legacy-only tests moved to the archive).
- The user's case: village, 14 requests, plan used, finalize, download PDF/xlsx works.

## Open after 0.7.1
- Public demo (GRIDFORM_DEMO=1 on Render): accounts are off, so visitors only see "Projects need an account". Proposed: a "Try the demo" guest login. Awaiting Mohamed's decision.
- Saved step titles are English in the German UI (steps store only kind/title/note). Fix: store the measure on repair steps and render the title via t().
- Old desk saves in the legacy `projects` table are no longer reachable from the app (by decision).
