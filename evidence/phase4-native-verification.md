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
