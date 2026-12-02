Current candidate update: see [Phase 4 reconciliation and acceptance board](phase4-review.md) and [native diagram export](native-powerfactory-diagram.md). The following is the retained implementation history; early descriptions of electrical-only export are superseded by the new optional graphical writer.

# Phase 4: external validation, research communication and publication

Status: first PowerFactory acceptance checkpoint, 2 December 2026. Based on GRIDFORM Connect 0.8.0. This is work in progress, not the completed Phase 4 release.

## Approved outcome and order

1. Build a reusable, explicit, fail-closed DGS snapshot exporter and a small external acceptance pack. The user imports it in PowerFactory, shares the actual output, and we investigate discrepancies before proceeding to complete saved projects.
2. Export a selected immutable project version, workflow step and operating case. Resolve the saved equipment repairs and decided requests through the same calculation path used by the app. Include the exact input network, hashes, mapping, unsupported features and independently readable expected results. Add an owned download endpoint and a clear PowerFactory export control in the workspace.
3. Run all six bundled SimBench models, original and representative repaired/requested states. Produce a reproducible study matrix. Import at least the city baseline and repaired city into PowerFactory and compare every bus voltage, branch current/loading, transformer loading and network loss with declared tolerances. Record the PowerFactory version and settings. A software round trip alone is not independent validation.
4. Extend the existing Evidence view into a readable Research & Evidence page. Explain the question, source network, assumptions, method, result, interpretation and limitations for each published finding. Show original versus repaired versus additional requests; transformer overload, voltage rise/drop, simultaneous charging and solar, representative-day versus stress-snapshot results. Link each finding to a saved run and downloadable source data. Keep no-solution and failed calculations visible. Do not invent findings or universal best repairs.
5. Prepare a clean GitHub source release, README, architecture/run instructions, reproducibility commands, screenshot/demo guide, contributions record and evidence index. Review code/data licenses, especially SimBench redistribution and attribution, before public distribution. Exclude user databases, sessions, imported personal grids, credentials, generated environment files and temporary logs. Keep tito/12345 local only; public deployment must not silently provision this credential. Preserve appropriate dependency notices. Verify a clean install, full regression suite and browser workflow before declaring release readiness.

The public repository is prepared before publication. No public repository has been created or pushed at this checkpoint.

## First implementation

`src/gridform/powerfactory.py` exports balanced 50 Hz fixed-PQ snapshots to DGS 5.0. The entry point is `export_snapshot(net, name)`. It validates the supported scope, builds element/type/cubicle tables and returns text plus a manifest. `reference_results(net)` uses the production GRIDFORM solver settings on a copy.

Positive-sequence line capacitance changes units from nF/km to microfarads/km. Transformer copper loss is calculated as `vkr_percent * sn_mva * 10` kW. The vector group must be explicitly available or identifiable in the recorded source type and agree with the phase shift. Fixed taps are preserved, automatic regulation is disabled. Parallel lines become separate identical circuits; current must be summed and loss aggregated when comparing these to one pandapower row.

Static generation is a negative constant-PQ load in this compatibility mapping. This preserves the balanced snapshot power injection; it does not export a PV inverter model, reactive-power controller, protection or dynamics. Static-generation reactive power is sign-converted as well. Voltage-dependent loads, unsupported element tables, controller tables, parallel/derated transformers, phase-shifting tap changers and non-50-Hz networks fail explicitly. Transformer zero-sequence properties and diagrams are not exported. The files are for balanced load flow only.

All import files contain no post-import script or automatic command. The source project and saved data are not changed. The application version remains 0.8.0 until Phase 4 acceptance is complete.

## First external tests

- 01 Transformer Load: 20/0.4 kV, 400 kVA Dyn5 transformer; 100 m cable; 80 kW + 20 kvar load.
- 02 Solar Export: same equipment; 11 kW + 2 kvar demand and 40 kW fixed solar injection. Tests reverse power flow and sign conversion.
- 03 Fixed Tap: same load as 01, HV tap -1 at 2.5% per step. Tests ratio direction.

Each package case includes DGS, exact pandapower JSON, reference results and mapping/hash manifest. Expected results are predictions from pandapower, not PowerFactory observations. External status is pending.

Initial investigation tolerances: voltage 0.0001 p.u.; current 0.1 A; loading 0.1 percentage points; active power/loss max(0.01 kW, 0.5% of reference magnitude). These are comparison criteria, not regulatory limits. Collect enough decimals before judging a difference. A mismatch requires explanation; never loosen a tolerance merely to mark a case passing. Transformer equivalent-circuit conventions and tap treatment must be investigated if differences are systematic. A successful solver message alone is insufficient.

## Verification at this checkpoint

Command: `PYTHONPATH=src python -m pytest tests/test_powerfactory_export.py tests/test_reference_powerfactory.py -q`.

22 checks passed, including syntax/table shape, identifier uniqueness and reference integrity; units; load/generation scaling and signs; fixed tap direction; parallel circuits; rejection of unsupported settings; all six bundled snapshot inventories and pandapower convergence; and the existing user-recorded two-bus regression. These do not assert PowerFactory has executed the new exports. No full-suite or browser release acceptance has been run for this checkpoint because the web application is unchanged.

## References used for the compatibility design

- DIgSILENT data converters: https://www.digsilent.de/index.php/en/data-converter.html
- DIgSILENT DGS Interface, document version 007, PowerFactory 15, 17 February 2014, sections 3 and 6.7. Consult the copy supplied with the installation via Help / Additional Packages / DGS Data Exchange Format. A public mirror was used for the attribute descriptions: https://studylib.net/doc/27003177/dgs-interface . No copy of the manual is redistributed.
- pandapower transformer documentation: https://pandapower.readthedocs.io/en/stable/elements/trafo.html . The implementation and reference calculations use the project's pinned pandapower 3.2.1, not the current documentation version as a dependency.

## Remaining work after the user's first import

Record observed results and import messages; resolve any discrepancies; integrate saved-project export; complete matched city cases; populate research findings from measured runs; review source/data licensing and publication security; run release tests and a clean extraction/startup test; prepare the final source archive. The first test archive is not the final application release.

## Saved-project implementation update

The owned `powerfactory.zip` endpoint now exports the selected immutable version and workflow step. The Download menu passes both selections. The bundle includes every sampled scenario, study inputs and provenance, per-case DGS manifests and pandapower expected results. Each reconstructed case is compared against production assessment results before delivery. Empty request lists retain the production zero-device representation, preventing numerical drift in near-zero line losses.

The Evidence view includes research explanations, the three user-executed small-circuit voltage comparisons, and the recalculated six-network baseline table. `docs/research.md` explains interpretation and authorship. `scripts/reproduce_research.py` regenerates the source JSON. Public product text uses the PowerFactory product name. Exact test environment remains in the technical observation record.

Remaining external dependency: the complete saved city network has not yet been imported and numerically compared by the user. Source code publication license remains a release decision. Browser verification in the current environment requires a working Chromium executable. These are open release gates, not completed checks.
