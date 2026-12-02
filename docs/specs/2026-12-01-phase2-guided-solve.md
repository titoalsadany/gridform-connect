# Phase 2: guided solving and a trustworthy engine (GRIDFORM 0.7)

Status: draft for Mohamed's approval. Nothing in this document is built yet.

## 1. The question the tool answers

"Can this street accept these chargers and solar systems? If not, what is the lowest-cost plan we tested
that gives the requested service, and how can someone check the answer?"

## 2. The gap this phase closes

In 0.6.1 the joint check finds problems ("Cable 2 at 107 %") but the only way forward is to open a single
request, whose Fixes tab tests that request alone and says "No fix needed". The user reaches a dead end.

The engine to solve it already exists: `planner.solve` searches measure sets for all requests together,
cheapest first, under a policy (`full_power`, `allow_dimming`, `allow_limits`). The project workspace never
calls it. Phase 2 puts it at the centre of the workflow.

## 3. Rule against new gaps: every state has one next action

The workspace is a state machine. Each state names exactly one primary button. A browser test walks every
state and fails if a state has no primary action or the action leads nowhere new.

| State | Shown | Primary action |
|---|---|---|
| S0 Grid not checked | the original grid | **Check the grid** |
| S1 Grid has its own problems | the problems, highlighted on the map | **Solve grid problems** |
| S2 Grid clean, no requests | "ready for requests" | **Add a request** (click a home) |
| S3 Requests changed since the last check | "result out of date" | **Check all requests together** |
| S4 Joint check: new problems | each problem, the cable/home lit up, the requests that cause it | **Solve these problems** |
| S5 Plans ready | plans in two groups (below) | **Use this plan** |
| S6 Joint check passes | "all requests fit, margin left" | **Finalize project** |
| S7 Calculation failed / did not converge | "Unresolved", never green | **Retry** or **Change the inputs** |
| S8 No tested plan works | "No feasible plan among the measures tested" with what was tried | **Change requests** |
| S9 Finalized | the report | **Download** |

Undo (Ctrl+Z), Redo and History work in every state; each action is a saved version.

## 4. The solve step (S4 → S5 → S6)

1. "Solve these problems" starts a background job for the current saved version (see 6).
2. The job runs `planner.solve` with the project's assumption and repairs under two policies:
   - **Full service:** every request at its requested power. Grid measures only.
   - **Flexible:** §14a dimming or power limits allowed; the reduced kW is shown next to the saving.
3. Each plan shows: measures, total cost with its cost lines, before → after of the binding asset,
   remaining margin, and the kW not delivered (flexible only). Full-service plans are never ranked
   against flexible ones as if equal.
4. "Use this plan" writes the measures and decisions as one new version and re-runs the joint check
   automatically. If something is still open the flow returns to S4 for that problem.

## 5. Engineering correctness (from the agreed Phase 2 list)

- **Real transformer replacement.** A size change replaces the whole unit from a documented catalogue
  (rated power, vk %, vkr %, no-load losses, tap range and step), not only `sn_mva`. Source of each value
  recorded in `data/equipment.json`.
- **Cable reinforcement** uses the existing cable's type for the parallel cable, with length and cost per
  metre shown.
- **Failure handling.** A non-converged or failed run is `unresolved`, can never count as a pass, and
  blocks Finalize. "No feasible plan among the measures tested" when every plan fails.
- **Results belong to a version.** Every result stores the version and an input hash (network, assumption,
  repairs, requests, decisions, solver version). A result whose hash differs from the current version is
  shown as out of date and cannot be used for a decision or report.
- **Losses and margins** (voltage, loading, losses) shown for each plan, before and after.

## 6. Background runs

Solve jobs run in a worker thread with a job id, progress ("plan 7 of 20"), cancel, and a result tied to
the version that started it. The page stays usable while a job runs. Cache key = the input hash.

## 7. Acceptance checks (each is an automated test)

| # | Check |
|---|---|
| A1 | Reference networks reproduce expected results (five-house vs reference circuit, PowerFactory home voltage 0.99848 p.u. within 1e-4). |
| A2 | A known overload fails: the 10-request city case of the screenshot reports Cable 1 and Cable 2 above 100 %. |
| A3 | A failed calculation cannot become a pass: a forced non-convergence gives `unresolved`, Finalize is refused. |
| A4 | Changing inputs invalidates old results: after a request edit, the old check is marked out of date and "Use this plan" from it is refused (409). |
| A5 | Guided walk: browser test from new city project to Finalize using only primary buttons, no dead end. |
| A6 | Joint solve: the screenshot case gives at least one full-service plan that holds, and its cost lines add up. |
| A7 | Transformer replacement uses catalogue impedance: a 630 → 800 kVA swap changes vk/vkr and losses, pinned by a test that fails with the old shortcut. |
| A8 | Undo of "Use this plan" removes its measures and decisions in one step. |

## 8. Out of scope for Phase 2 (later phases)

- Phase 3 Research: hosting capacity per home/feeder, request order, coincidence sensitivity, year profiles,
  2024 vs 2034, more SimBench grids each with an import record.
- Phase 4 Exports: Netzplanung Excel workbook; PowerFactory DGS export compared on the full city case.
- Phase 5 Release: Windows launch test, timings on Mohamed's laptop, "How GRIDFORM was built and checked".
- Reactive-power control of solar, charger scheduling, batteries as measures.

## 9. How the work is done

Spec (this file) → mockup approved by Mohamed → builders per part in separate branches with gates →
orchestrator re-runs every gate → fresh reviewer with spec + diff only → fixes → browser walk → release.

## 10. Open items found during Phase 2 (filed, not yet fixed)

- Transformer catalogue: pandapower's 250–630 kVA types are pre-Ecodesign (630 kVA: P0 1.65 kW) while 800/1000 kVA use EU 548/2014 Tier 2 limits (800 kVA: P0 0.585 kW). Losses jump across the 630/800 boundary. Decide: Tier 2 values for every size. i0 for 800/1000 kVA is an assumption (no published value found).
- Finalized states can still arrive by import, demo copy and restore without the finalize check; two shipped demos are finalized — check that their joint checks pass.
- health._CACHE and engine._BASELINES keep failed results; a one-off failure is reused for identical inputs.
- Exceptions inside runpp other than ValueError, FloatingPointError, LoadflowNotConverged still give a 500, not "unresolved".
- PDF/Excel have no dedicated "did not finish" wording for an unresolved final check.
- validation.json is stale (test_shipped_validation_file_matches_a_fresh_calculation fails); rebuild at release.
- scripts/check_ui_account.py times out on a hidden `#net` select (legacy network page). It fails the same way on the imported 0.6.1 build (a21e115): pre-existing, not a 0.7 regression.
- A second reinforcement of a route that already has a parallel cable is not offered (no measure kind for a counted extra cable yet).
- Near voltage ratios (e.g. 21/0.4 kV) get no catalogue transformer; product decision open.
- Solving takes about 1–2 minutes for 6–7 requests on this machine; laptop timings still to measure.
