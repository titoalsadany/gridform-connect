Historical milestone document. Current status and supported claims: [Phase 4 acceptance board](phase4-review.md), [Project overview](project-overview.html), and [Research & Evidence](research-evidence.html). Earlier screen names, study numbers and test counts are not current release acceptance.

# GRIDFORM interview walkthrough and release brief

Run start-windows.ps1 in the extracted gridform folder. Use the printed address, sign in as tito with 12345, then choose Projects. The launcher prefers port 8000 and chooses a free local port when it is occupied.

## Three-minute walkthrough

1. Open a copy of **Village today · stress test** under Demo projects. This saved example already has a history. Select the original step to explain what happened before anyone applied.
2. Select the grid repair. The modelled tap adjustment costs €300. A transformer tap changes the voltage delivered to homes. Point at the affected equipment and compare the voltage with the selected limit.
3. Select the step that adds 14 requests. Follow NA-2619 to the 630 kVA replacement decision. The history also contains three decisions that reduce requested power. Show requested and delivered power before discussing savings.
4. Open the final step and its report. Identify which costs belong to the existing village and which belong to connections. Reopen the named copy from Projects. To demonstrate a live calculation, create a fresh village project with the same stress assumption and reproduce the starting-grid check.
5. The separate Village 2034 example uses default assumptions and contains two stored repairs. Its history ends after the cable repair. Run the relevant checks before describing its outcome.

## Copy-paste brief for the senior engineer

Work from the attached GRIDFORM Connect 0.6.0 source and the two bundled project histories. Deliver a runnable Windows release for a distribution-planning student interview. Preserve existing project files and histories. Begin by reproducing the current village demo and recording observed results. Use the stress-test village as the primary acceptance fixture.

1. Make Projects the obvious entry point for the interview. Present Original grid, Repairs, Requests and Final review in order. At every stage show one next action, what changed, and whether the calculation and save completed. Keep detailed tools accessible under advanced navigation. Hide duplicate introductions after checking their entry points and users.
2. Trace the UI through gf-project.js, the API, project validation and persistence, pandapower calculations and project_report.py. Keep the calculation inputs and results authoritative on the server. Have the map, history, PDF and Excel read the same versioned result. Record model fingerprint, limits, demand assumptions, applied measures, delivered powers, solver version and cost basis.
3. Evaluate the original and modified networks under identical conditions. Report inherited, new and worsened violations as well as an absolute whole-grid verdict. A numerical failure or missing case must yield an incomplete verdict. Compare costs only for alternatives delivering equivalent service. Explain any nearly binding limit and report the remaining margin.
4. For engineering realism, validate a representative feeder against an independent calculation or a matched PowerFactory case. Document divergences in tap conventions, load coincidence, cable parameters, transformer impedance and voltage control. Use catalogue data for a named replacement when available. Label estimated costs and benchmark assumptions. Add regulated taps only with measured-bus feedback, deadband, tap bounds and tests across changing demand.
5. Verify named project persistence, stale edits from two tabs, failure during saving, restore, export/import, duplicate submissions and restarting during a check. If calculation results depend on an open browser, implement durable jobs with progress and atomic result saving. Preserve the last successful version on failure.
6. Run the project and report tests plus an actual Windows browser walkthrough. Test occupied port 8000, first and repeated launches, a passing urban baseline, the failing village stress baseline, a jointly overloaded plan and a case with no passing repair. Reconcile exported figures with the visible saved version. Deliver the revised code, reproducible commands, actual pass/fail evidence, screenshots and a short list of remaining limitations.
