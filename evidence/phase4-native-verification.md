# Verification record

Checks recorded on 2 December 2026 for GRIDFORM Connect 0.8.0.

| Check | Result | Record |
| --- | --- | --- |
| Regression suite | 394 passed, 6 skipped, 1 upstream warning | [Log](phase4-native-regression.log) |
| Focused export, saved-state and research checks | 43 passed, 1 upstream warning | [Log](phase4-native-final-focused.log) |
| Browser workflow | Passed: city project, native/electrical exports, German option and public pages | [Log](phase4-native-browser-accepted.log) |

The six skips concern optional comparisons with the SimBench source package. The frozen packaged-network calculation and export tests ran. The focused run includes a research test added after the broad run started.

The wheel built and an isolated installed copy started successfully. Health and both documentation pages returned HTTP 200. This used existing runtime dependencies; a clean Windows dependency installation was not established by that check.

Seven saved village/city states were recalculated. Their full inputs, results, delivered service and costs are in `matched-project-research.json`. Both final example plans pass their sampled cases; the village plan reduces some requested ratings.

The user subsequently imported the minimal native PowerFactory case: its diagram appeared and its busbar report contained load-flow results. The rounded report does not establish exact numerical agreement or graphical editing. Selected earlier reference observations are in [PowerFactory results](powerfactory-phase4-user-results.md). Complete city comparison remains open.

The five-house teaching circuit lacks a supported explicit transformer vector group and is rejected by the exporter. All six packaged SimBench inventories passed the export checks. See [scope and remaining work](../docs/development.md).


## Release checks — 4 December 2026

A clean Linux environment using Python 3.12.16 installed the declared test dependencies successfully; `pip check` found no broken requirements. The complete suite passed: **409 passed, 6 skipped, 1 warning in 608.49 seconds**. The skips require the optional upstream SimBench package. The warning concerns Starlette's deprecated httpx test-client integration.

Focused regression checks for validation-cache provenance and the original validation/Excel failures passed: **16 passed, 1 warning in 42.59 seconds**. Study identifiers still retain their execution environment. Cached validation evidence is reused only when its recorded inputs and environment match.

The built wheel was installed outside the source tree. Its application endpoints responded correctly both through the test client and through a running Uvicorn server. Linux and Windows Python 3.12 CI jobs are configured; the updated remote jobs and actual Windows execution have not yet run. The tested dependency versions are recorded in `requirements-tested.txt`.


## Request guidance and source-rating checks — 4 December 2026

Local regression: **418 passed, 6 skipped, 1 upstream warning in 610.36 seconds**. Focused workload, solve and import checks: **30 passed, 1 warning in 81.67 seconds**. JavaScript syntax, static German translations and direct request-guide logic checks pass. Browser rendering was not reverified because the browser test environment was unavailable.

The previously published release passed Linux CI (409 passed, 6 skipped). Its Windows CI stopped at dependency checking before pytest due to an unrelated runner-global pipx/packaging conflict. The proposed CI workflow isolates project dependencies in a virtual environment; a Windows pass for this correction is still pending.
