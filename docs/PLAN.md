Historical milestone document. Current status and supported claims: [Phase 4 acceptance board](phase4-review.md), [Project overview](project-overview.html), and [Research & Evidence](research-evidence.html). Earlier screen names, study numbers and test counts are not current release acceptance.

# GRIDFORM Connect 0.7.1 — plan and status

Last updated: 1 Dec 2026. This is the single place that says where the project is.

## Goal
A portfolio product for grid-planning and energy Werkstudent applications in NRW:
upload a list of grid connection requests, get each one checked by a real power-flow
calculation, and see why a request fails in 3D, in a table, and as a step-by-step explanation.

## Milestones

| # | Milestone | Status |
|---|-----------|--------|
| 1 | Calculation engine, API, saved studies, tests | Done (Phase 2) |
| 2 | Batch checker: upload CSV/Excel, check every request, export results | Done (this release, 0.3.0 work) |
| 3 | Workspace with three views: 3D, Table, Explain; plain-language notes; zoom and reset buttons | Replaced by the milestone 4 workspace (old page kept as classic.html) |
| 4 | Realistic German benchmark network: SimBench rural village, 118 homes, 9 feeders, 400 kVA substation; hosting-capacity map; tap and parallel-cable measures; new three-mode workspace (Requests, Capacity map, Grid data) | Done, first version |
| 5 | Fixes that are calculated, not guessed: power limit, 4.2 kW dimming, inverter reactive power (cos φ 0.90), 150 mm² cable | Done, first version (Q(U) curve control still planned) |
| 5b | Request queue (arrival order, approved requests join the grid); network import with data check (pandapower JSON or Excel); Excel report (summary, voltages, cable loading, assumptions) | Done, first version |
| 5c | Second network (SimBench urban district) and validation table across three networks; day simulation in quarter-hours with §14a dimming loop, curtailment and a battery; auto-resolve (tap step, then power limit with reserve); (the Learn lab was removed in 0.7.1) | Done, first version |
| 6 | One-page PDF report per request; German/English switch | Planned |
| 7 | Export of the network for PowerFactory users; second-solver cross-check | Planned |
| 8 | Online demo, GitHub repository, portfolio case study | Planned |

## Rules we keep
- Every number on screen comes from a calculation; nothing is invented.
- No claim of VDE or operator compliance. The verdict always says engineering review is required.
- A feature is done only when its tests pass.
- Tito must be able to explain each milestone before the next one starts (see study sheet, to be written).

## How to run
    python -m pip install -e '.[test]'
    python -m pytest -q
    python -m uvicorn gridform.api:create_app --factory --port 8000
Open http://127.0.0.1:8000, then use "Upload requests" or the sample file.

## Upload format
Columns: id, kind (ev or pv), bus (home number: 1-118 for the village, 1-5 for the training street), p_kw.
CSV or .xlsx, at most 50 rows. German files with semicolons and decimal commas work.

## What the app shows (0.7.1)
A saved project with four views: Map · Capacity · Grid data · Evidence. The old desk is in `archive/legacy-desk/` (tag `legacy-desk-0.7`); the milestone notes below describe it as it was built.

## What the workspace shows (milestone 4)
- Requests: an inbox of connection requests, each checked in 6 cases (high load and high solar, at 70/80/90 % household load).
  The view opens on the worst case. Why: the element closest to its limit, the margin before and after, and the voltage along the cable.
  Fixes: power limit, §14a dimming to 4.2 kW, reactive power (solar), a parallel cable, a transformer tap step; each one recalculated.
  Process tag: wallboxes above 12 kVA need operator approval, smaller ones are registered only (NAV §19(2)).
- Capacity map: the largest single new EV charger or solar system every home can take (bisection, then confirmed by the full engine).
- Grid data: substation, feeders, data source, licence and every change made when importing the benchmark.

## Research notes behind milestone 4
- SimBench cases hL (high load) and lPV (low load, high PV): Meinecke et al., Energies 13(12):3290, 2020.
- Wallbox registration and approval above 12 kVA: Bundesnetzagentur FAQ on NAV §19(2).
- §14a EnWG: controllable devices may be dimmed but keep at least 4.2 kW (Bundesnetzagentur).
- The ±10 % band is a study setting from EN 50160, not an operator's planning split; this is stated in the app.

## Queue, import and Excel report (milestone 5b)

- **Each alone / In arrival order.** In arrival order, request N is checked on today's grid plus every earlier request that fitted in every case. Fixes for that request are calculated on the same grid.
- **Import a network.** In the New project form (Import a network…). Accepts a pandapower JSON file (`pandapower.to_json`) or Excel file (`pandapower.to_excel`), up to 5 MB, 600 buses and 200 homes. The file is never executed: only network tables are read. The data check fixes what it safely can (closed bus couplers, open switches, parts out of service) and lists every change; rings, several transformers, controllers and other files are refused with the reason. The report stays under Grid data.
- **Export Excel.** Four sheets. Margins below zero, voltages outside the band and overloaded cables are marked red. The worst case uses the same rule as the engine.
- Imported networks are kept in server memory (last 8) and are gone after a restart.

## Networks, validation, day simulation, auto-resolve (milestone 5c)

- **Networks.** Rural village (118 connection points, 400 kVA) and urban district (53 connection points, 111 customers, 630 kVA), both SimBench. Rebuild with `python scripts/build_simbench_snapshot.py [urban6]`, `python scripts/build_profiles.py <kind>` and `python -m gridform.hosting <network id>`.
- **Validation** (`validation.py`, Evidence view). Six checks per network: power balance, second algorithm (backward/forward sweep), an independent numpy sweep, monotonic response, exact edge of the capacity map, reproducible hash. Plus four standard requests. Shipped in `data/validation.json`; "Calculate again now" reruns it live.
- **Day simulation** (`timeseries.py`, the Day tab of a request). 96 quarter-hours on the day of the year with the highest demand (chargers) or the highest solar surplus (solar). Closed loop: simulate, find quarter-hours outside a limit, dim to 4.2 kW or curtail only there, simulate again until nothing new is found. Optional battery with a fixed rule, and a demand factor to test growth.
- **Finding to explain.** The village's yearly demand peak is 43 % of the sum of rated household demand; the static check assumes 70–90 %. That is why a request can fail the worst case and still fit on every quarter-hour of the peak day.
- **Auto-resolve** (third check mode). For a request that does not fit: one transformer tap step if it then fits in every case together with everything approved before (the step stays for later requests); otherwise the largest power that fits with a reserve of 0.5 pp voltage and 5 % loading; otherwise not approved, with the limit that blocks it and whether a second cable would be enough. Every choice is calculated again before approval.
