# GRIDFORM Connect 0.7.1

GRIDFORM checks whether new electrical loads (EV chargers, heat pumps, rooftop solar) fit on a low-voltage grid, with AC power flow (pandapower) on SimBench benchmark grids. One saved project carries a grid from its first check to the final report, and every step is saved as a version. Version 0.7 adds **guided solving**: when requests together break a limit, the tool tests plans for all of them at once and applies the one you choose.

## Start on Windows

0. You need **Python 3.11, 3.12 or 3.13** (3.12 recommended: `winget install Python.Python.3.12`). Newer versions such as 3.14/3.15 have no ready-made pandas/scipy packages yet. The launcher picks a supported Python by itself and stops with a clear message if there is none.
1. Extract the ZIP. Open the inner `gridform` folder (it contains `pyproject.toml` and `src`).
2. Right-click `start-windows.ps1` → **Run with PowerShell**. Or, in a VS Code terminal in that folder:

   ```powershell
   powershell -ExecutionPolicy Bypass -File .\start-windows.ps1
   ```

   The first run creates `.venv`, installs the app (a few minutes) and creates the demo user **tito / 12345**. Later runs start in seconds. The launcher prints the local address and opens it, choosing a free port if 8000 is occupied. Keep the window open; **Ctrl+C** stops the server.
3. Manual way (any system): `python -m venv .venv`, then `.venv\Scripts\python.exe -m pip install -e .`, `.venv\Scripts\python.exe scripts\add_user.py tito 12345`, and `.venv\Scripts\python.exe -m uvicorn gridform.api:create_app --factory --host 127.0.0.1 --port 8000`. On macOS/Linux use `.venv/bin/python`.

Your projects live in `data/studies.sqlite3`. Copy that file (with the server stopped) to move everything to another computer, or download single projects as `.gridform.json` files.

## How a project works

A project has four views, in the header next to Projects: **Map** (the grid and its steps), **Capacity** (the largest EV charger or solar system each home can take, for the selected saved version and step), **Grid data** (the model behind the project) and **Evidence** (checks and receipts). Everything lives inside the project.

1. **Projects → New project.** Name, grid (Village today / 2024 / 2034, City today / 2024 / 2034, five-house demo) and the load assumption (default range, or stress test 70–100 %). The assumption stays visible on every screen because it changes the answer.
2. **Step 0 · Original grid.** The grid is checked with zero requests. Problems found here belong to the grid, not to a customer.
3. **Repairs, cheapest first.** Click one to preview it on the map (amber "Preview, not saved"). **Use this fix** saves it as the next step; it becomes the starting grid for every request.
4. Click a home → **Add connection here** → enter kW → **Add this request**. The saved version appears before the electrical checks finish. You can also use **Add requests** for a CSV or example list, then **Check all together**. New problems are listed apart from problems the grid already had. Each request keeps its tabs: Why, Fixes, Cost comparison, Rules, Day, Evidence, calculated on the project's repaired grid and load assumption.
5. **Solve these problems.** When the requests together cause new problems, the panel names the cable or home and the requests that cause it (they light up on the map). **Solve these problems** tests plans for all open requests together, in the background with progress. Plans come in two groups: **Full service** (every request at its requested power, grid work) and **Flexible** (§14a dimming or power limits, with the kW not delivered shown). Each card shows cost lines, the limiting element before → after, the margin left and the losses. **Use this plan** saves it as one version and checks the grid again automatically; one Ctrl+Z removes the whole plan.
6. **Continue or stop.** Add more requests and solve again (decided requests stay as decided unless they cause a new problem), or decide a single request yourself in its Fixes tab (accept, limit, §14a dimming, grid work, reject). A calculation that did not finish is shown as *Unresolved* with its reason and a **Check again** button; it never counts as a pass.
7. **Finalize** (only when the final check holds) → summary with before/after per step and total cost; download the report PDF (EN/DE), the results workbook (.xlsx) and the project file (.gridform.json). **Reopen** continues it later.

A submitted request, repair or decision creates a saved version. **Ctrl+Z** outside a text field undoes the last saved project edit. The **History** picker opens any older version read-only; "Continue from this version" makes it current again as a new version. Nothing is overwritten.

## A five-minute interview demo

1. Sign in as tito. On **Projects**, open a copy of the demo **Village today · stress test**.
2. Click **Step 0**: Home 24 gets 0.8986 p.u. at 100 % household load, below the 0.900 limit, with no requests at all. "This is the grid's own problem, so I fix it first."
3. Click the tap step: lowest voltage 0.9253 p.u. for €300. Point at the trade-off: on the high-solar day Home 24 rises to about 1.099 p.u., close to the 1.10 limit.
4. Click **14 requests added**: together they push the transformer to 141.5 % and the far end to 0.8765 p.u. — all marked *new*.
5. Walk down the plan: a 630 kVA transformer (€18,000), §14a dimming for NA-2611, power limits for NA-2613 and NA-2618. The final check holds (lowest 0.9071 p.u., transformer 85.0 %). Total €18,300: €300 for the grid's own problem, €18,000 for the new load.
6. Open **Download → Report (EN or DE)** and show one page.

Second story: the demo **Village 2034** — the transformer is at 150.1 %. A 630 kVA unit fixes the load but Home 73 then reaches 1.1006 p.u. on a sunny day, so a second cable is also needed (total €53,772). One problem is load, the other is solar.

Opening line you can adapt: "I built a low-voltage planning tool. It first checks the existing grid, fixes its own problems at the lowest cost, and then judges each connection request only on what that request adds. Every decision is saved with its numbers, so the final report shows why each euro is spent."

## How the results are checked

- **PowerFactory reference.** The two-bus test grid (400 V, 100 m cable, 11 kW + 2 kvar) was exported as DGS and run in DIgSILENT PowerFactory: home voltage 0.99848 p.u., cable loading 8.07 %. pandapower gives 0.9984814 p.u. and 8.08 %. This is an automated test (`tests/test_reference_powerfactory.py`).
- **A plan is offered only if it holds.** Each plan is checked on exactly the grid it creates when applied, under the project's load assumption, with all requests together.
- **Failed calculations are never a pass.** A non-converged load flow is *Unresolved*, blocks Finalize and is not cached.
- **Results belong to a version.** A plan from before a change is refused ("the project changed after this solve").
- **Transformer swaps install a catalogue unit** (impedance, losses, tap range) from `src/gridform/data/equipment.json`, with the source of every value.

## Your own model

In **Projects → New project**, use **Import a network…** to bring in a plain pandapower JSON or Excel file; the accepted network becomes the form's grid choice. The supported scope is a radial low-voltage network connected to one transformer. Review the warnings and conversion comparison before accepting. In the project's **Grid data** view, download the normalized model and conversion receipt. The receipt gives source names and IDs, a file fingerprint, and the maximum voltage and loading differences found in the matched baseline.

Use the same browser profile or sign in to find its saved uploads, studies, and reviews. Anonymous work is scoped to its browser cookie and signed-in work to its account. Signing in starts a separate workspace. Existing unowned study rows from older builds stay in SQLite and are excluded from user listings. The default database is `data/studies.sqlite3`. Preserve the database and your account credentials if moving your work to another machine.

## Review boundaries

- Costs are planning assumptions, not official prices. Some saved step titles remain in English; the results workbook defaults to German and the PDF report exists in English and German.

- The demo uses teaching and SimBench benchmark grids. The solver checks discrete operating points. The charging window uses equal power sharing and a single arrival/departure window, with no battery losses or time-varying control.
- The new site power cap is a voluntary planning scenario. The older §14a and PV tools use simplified control assumptions. German applicability, equipment ratings, protection and the actual operator criteria require separate review.
- The conversion comparison uses the same AC solver on cleaned source and normalized models. The benchmark validation separately includes a NumPy voltage sweep with simplified impedances. PowerFactory snapshot export is available within its documented scope; broader external acceptance, CGMES, practitioner review, commercial validation and multi-user team approval remain future work.
- The local worker queues solve jobs, keeps their results and stops between calculation groups on cancellation. An interrupted job must be run again after a restart. Use one server process.
- The plan summary is generated from stored rules and results. It can highlight a demand-sensitive option and show how the answer changes. A generative AI integration is outside this build.
