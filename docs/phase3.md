# Phase 3 implementation and acceptance plan

The approved purpose is to study how a saved low-voltage network can accept additional charging and solar, find feasible alternatives under explicit assumptions, and retain reproducible engineering evidence.

## Delivery sequence

1. Saved-version capacity. Select a project version and step. Resolve the equipment repairs and effective decided connections belonging to that step. Search an explicitly bounded power range. Test the candidate against every discrete operating case and demand sample. Existing unresolved or violated limits prevent an unconditional capacity claim. Preserve failed, unresolved, zero capacity and search ceiling as distinct outcomes. Individual home capacities are alternatives, never an additive street total.
2. Group research. Select homes and a connection type, explicitly choose requested power or a search range, then test all devices together. Record the first limiting equipment and distinguish existing violations from introduced ones. Report feasible plans among tested alternatives. Retain the requested service next to any reduced service.
3. Profile research. Reuse existing SimBench profile calculations with the saved repairs and other decided connections. Record the assumptions about the timing of those connections. Report energy delivery, curtailment and duration of violations. Do not equate representative-day studies with an annual or measured forecast.
4. German planning workbook. German default, optional English. Cover project identity, version, assumptions, source, connection register, equipment changes, violations, alternative costs and history. Units in headings, filters, frozen panes, printable repeated headers and legible formats. Preserve formulas as text where user-controlled strings begin with spreadsheet formula characters. The layout is a GRIDFORM planning proposal. An employer template requires an actual supplied template.
5. Engineering review. Maintain a criteria register identifying standard edition, implemented checks, source and remaining review. Add actual network outages before describing a case as contingency validation. Treat section 14a as conditional temporary consumption control. Require equipment source traceability and installation cost assumptions.
6. Export validation. Excel values must agree with the saved calculation. Full-city PowerFactory export requires matched element inventories and parameter mappings, the same operating case, convergence, tolerance-based voltage/loading/loss comparisons and recorded unsupported elements. The small test-grid comparison is the existing external evidence. PowerFactory installation testing remains a separate acceptance dependency.

## Architecture

Continue the existing FastAPI application and SQLite ownership/version model. Add focused project study modules reusing the existing power-flow engine and step-state resolution. Calculations identify immutable inputs. Frontend caches and outstanding responses must be scoped by project, version, step and study settings. Failures must not leave a passing or obsolete badge visible. Background work must report progress and errors. Reuse stored results only when model, equipment, assumptions and solver identity match.

## Verification

Run targeted regression tests for changed logic, API ownership and invalid inputs. Test original versus repaired grids, rejected and limited connections, stale results, non-convergence, search ceilings and failed baseline. Open generated workbooks with openpyxl and check values and layout. Browser acceptance covers login, selected step, capacity, adding a connection, research, report download, history and reopening. Run existing checks required by the repository. Record executed tests separately from intended checks and independent external validation.

## Criteria sources for review

- VDE-AR-N 4100:2026-04, customer installations. https://www.vde.com/de/fnn/themen/tar/tar-niederspannung/tar-niederspannung-vde-ar-n-4100
- VDE-AR-N 4105:2026-03, generation connections. https://www.vde.com/de/fnn/themen/tar/tar-niederspannung/erzeugungsanlagen-am-niederspannungsnetz-vde-ar-n-4105-2018
- Westnetz TAB effective 1 November 2026. https://www.westnetz.de/content/dam/revu-global/westnetz/documents/bauen/ihr-weg-zum-netzanschluss/niederspannung/tab-niederspannung-ab-01112026.pdf
- Bundesnetzagentur controllable consumption. https://bundesnetzagentur.de/DE/Vportal/Energie/SteuerbareVBE/artikel.html?nn=779422

The public source pages establish the documents to review. A complete conformity assessment needs the applicable full requirements and network-operator criteria. Passing a voltage/loading screen does not establish protection, earthing, certification, power-quality or connection-document compliance.

## Using this release

Open the existing project and select the step to study, then Capacity. Choose EV or Solar, select a connection point and calculate. The result includes every snapshot scenario and load sample of that saved step. A blocked baseline is displayed explicitly. A result at 60 kW means the search ceiling was reached.

The simultaneous connection form accepts comma-separated source IDs such as home_24,home_25 and per-home powers such as 0,5,11,22. It tests equal additions at those homes jointly. The research table names the tested homes and powers. A representative-day form is available when the selected saved step has requests. Choose requested or decided power. Other decided requests follow the scheduling approximations displayed beside the result.

Use Saved research to retrieve the latest 100 studies in a project. Switch to a study's recorded version and step before opening it. Every completed run is stored in SQLite and has a JSON download with inputs and results. The project Excel includes saved research for the exported version. Keep the data folder to move these records to another installation. The .gridform.json project file exports project versions; it does not bundle research records or imported network sources.

## Release boundaries

Capacity runs on demand for a selected home and supports a 1–60 kW search in whole kW. Group studies accept up to 30 unique homes and 12 distinct power levels. These limits are visible computational scope, not equipment limits. Research uses existing saved equipment costs, without assigning new installation costs to hypothetical connections. Current studies use the application's single calculation lock and can wait behind another operation. The release includes representative-day studies; full-year dispatch and calibrated individual customer schedules require further work.

The workbook is an independently designed GRIDFORM format. Company-specific templates, full VDE/TAB conformity, protection coordination, actual N−1 outages and complete-network PowerFactory validation remain open acceptance items. Existing small-grid PowerFactory evidence is retained. The release does not add a complete network DGS exporter.

## Engineering review record

Implemented studies reuse balanced snapshot AC power flow and the existing day engine. Catalogue transformer replacement is retained. The capacity search enumerates descending whole-kW values and confirms every candidate against all sampled cases. Baseline violations and solver failure suppress an unconditional capacity maximum. A result at the bound is explicitly capped. Undecided requests retain requested power in capacity and group studies. Day studies include other decided requests and list excluded undecided ones.

Additional day devices use unity power factor. Other EVs share the same daily energy and arrival assumptions. The day source-voltage model differs from snapshot cases. These assumptions are returned and saved with each profile study. A passing result is valid only for the specified model and inputs.

The rules-reference sheet records applicable document editions as review sources. Full-text applicability, operator-specific planning thresholds, protection and neutral/phase verification require engineering review. There is no completed new compliance assessment in this release. The pricing of existing saved repairs is retained without interpreting it as an equipment quotation.

## Build and verification history

This version extends the uploaded 0.7.1 application. AI-assisted implementation was checked through code inspection, numerical regressions, API ownership/restart tests, Chromium workflows and generated workbook values. The user previously imported the small GRIDFORM network into PowerFactory and reported matching home voltage and cable-loading results; that existing record is distinct from these software tests. This release adds no new externally executed PowerFactory comparison. Personal contributions and authorship should be described only to the extent supported by the project history and the user's own work.
