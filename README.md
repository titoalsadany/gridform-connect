# GRIDFORM Connect

A browser tool for exploring low-voltage grid connections with Python, pandapower and SimBench.

**Actively developed.** This is a working development release. I am still improving the workflow, testing more networks and expanding the PowerFactory export. Updates will appear here as the project develops.

I’m Mohamed Khaled, an electrical engineering and information technology student at the University of Duisburg-Essen. I built GRIDFORM to understand how new EV chargers and solar systems affect a distribution grid, and how different planning choices change the result. It brings the network, requests, calculations and decisions into one saved project. Calculations run in pandapower.

## Start on Windows

Install Python 3.12. Download and extract this repository, then open PowerShell in the folder that contains `start-windows.ps1` and `pyproject.toml`.

```powershell
powershell -ExecutionPolicy Bypass -File .\start-windows.ps1
```

The first start installs the dependencies and can take a few minutes. Open http://127.0.0.1:8000 and sign in with **tito / 12345**. This account is created by the local launcher for trying the app on your own computer.

If PowerShell says the script does not exist, you are in the wrong folder. Open the extracted folder until you can see `start-windows.ps1`, then open the terminal there.

For macOS/Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python scripts/add_user.py tito 12345
python -m uvicorn gridform.api:create_app --factory --host 127.0.0.1 --port 8000
```

Use Python 3.11–3.13; Python 3.12 is recommended. Run one server process.

## Your first project

1. Choose **New project**, name it and select a network. **City today** is a useful place to start. Review the load assumptions before creating it.
2. Open **Original grid**. If it already has a voltage or loading problem, review a repair and choose **Use this fix** before adding connections.
3. Select a home on the map, choose **Add connection here**, and enter the charger or solar power in kW.
4. Add a few requests, then **Check all together**. A request can fit on its own and still cause a problem when combined with the others.
5. If new problems appear, choose **Solve these problems**. Compare the offered plans, their costs and the power each customer would receive. **Use this plan** saves your choice and checks the requests together again.
6. Add the next group of requests and repeat. When the final check passes, **Finalize** and download the report, Excel workbook or project file.

**Start small.** The joint planner solves up to **12 open requests at a time**. A project can hold up to **120 requests**, including decided ones. If the app asks for fewer new requests, keep a smaller group, solve and apply its plan, then add the next group. Requests already decided remain in the electrical check. New additions can affect earlier decisions, so always review the new joint result. Working in groups is practical, but may find a different plan from a larger optimisation.

You can undo a saved edit with **Undo** or **Ctrl+Z** outside a text field. **History** lets you inspect an earlier version; **Continue from this version** restores it as a new entry. To keep experimenting after finalising, reopen the project.

The request step shows how many requests are open and saved. If more than 12 need planning (including decisions that need to be reopened), use **Details per request** to review individual decisions before solving. Your saved requests remain in the joint check; the tool does not silently remove them.

## What the views show

| View | Use it for |
|---|---|
| Map | Select homes, add requests, review problems and apply plans. |
| Capacity | Estimate extra EV or solar capacity at the selected saved step, or run a representative day study. Capacity at different homes cannot simply be added together. |
| Grid data | Inspect the network and the equipment used at the selected step. |
| Evidence | Read the assumptions, checks and research, and review the PowerFactory comparison. |

The Excel workbook defaults to German. **Download → Project file** keeps the saved project history. Local accounts and projects live in `data/studies.sqlite3`; stop the server before backing up or moving the database. Imported networks also need their original network data when moving installations.

Imported networks are checked before normalisation. Invalid voltage, cable and transformer ratings are reported with the original table, element ID and field. Duplicate equipment labels produce a warning; IDs and values are not silently renamed or repaired.

## PowerFactory export

In a project, choose the saved version and step, then **Download → PowerFactory**. **Include native single-line diagram** is enabled by default. Import the DGS file into PowerFactory to inspect the electrical network and diagram. The export package includes expected pandapower results for comparison.

The minimal reference network has been imported successfully: its native diagram appeared and its load flow ran. Selected transformer, solar and fixed-tap reference calculations have also been compared. Larger diagram layouts and complete city comparisons are still being checked. Support applies to the documented balanced snapshot scope; unsupported equipment is reported rather than silently discarded.

[PowerFactory guide](docs/native-powerfactory-diagram.md) · [Recorded comparisons](evidence/powerfactory-phase4-user-results.md)

## Research and current scope

The package contains six frozen SimBench network snapshots and a small teaching network. SimBench supplies public benchmark models, not the measured network of a particular operator. GRIDFORM studies voltage, cable and transformer loading under stated assumptions, compares candidate measures and records the decisions.

The representative day study uses quarter-hour profiles. Its result applies to that day and its assumptions. Planning costs are estimates. A successful calculation is not an operator connection approval or a complete standards assessment.

[Project overview](docs/project-overview.html) · [Research and results](docs/research-evidence.html) · [Architecture](docs/architecture.md) · [Development status](docs/development.md)

Next work includes broader PowerFactory acceptance, clearer large-request workflows and more comparative studies. Numerical findings are linked to recorded evidence; unfinished checks remain labelled.

## Development

Activate the project’s `.venv` before running these commands.

```bash
python -m pip install -c requirements-tested.txt -e '.[test]'
python -m pip check
python -m pytest
node tests/request_guidance.cjs
```

The developer command uses the recorded dependency versions. The UI logic check needs Node.js; running the application itself needs Python. GitHub checks are configured for Python 3.12 on Linux and Windows. Tests cover calculation behaviour, saved projects, ownership, exports and reference cases. Recorded checks are in [the verification record](evidence/phase4-native-verification.md). The verification record identifies the checks run for this release.

Please include the network, assumptions, steps to reproduce and the error message when reporting a problem. Remove private network data and account details before sharing an example.

## Data and access

SimBench extracts retain their own licence terms: see [third-party notices](THIRD_PARTY_NOTICES.md). No source-code reuse licence has been selected yet.

For restricted sharing, use a **private GitHub repository** and invite individual GitHub accounts. GitHub repository access is separate from the app's local sign-in. A public portfolio repository is readable without a password. Never upload your local database, `.env`, tokens or private imported networks.
