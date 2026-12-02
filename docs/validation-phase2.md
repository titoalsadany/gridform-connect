Historical document from an earlier milestone. See README.md for the current state.

# Phase 2 validation record

11 November 2026. This record covers the local Python service and model registry. See Phase 1 validation for the analytical circuit derivation and modeling limits.

## Executed result

The integrated suite passed **56 tests**, with one upstream Starlette TestClient deprecation warning about its httpx integration. Exact command: `.venv/bin/python -m pytest -q`. Captured output: `evidence/pytest-phase2.txt`. Tested package versions belong in `requirements-tested.txt` when the final build is packaged.

Coverage includes:

- Existing analytical voltage/current/loss checks and conservation; the closed-form resistive circuit now also checks GRIDFORM's result extraction.
- Public four-bus electrical-parameter preservation against the installed upstream factory, supported bus IDs, topology and model-fingerprint drift.
- Real-engine API requests, invalid and nonfinite values, no saved record after invalid input, missing IDs, bounded history size and busy-calculation rejection.
- Saved input/results surviving service reconstruction, attachment export, new child records for reproduction and unchanged original records.
- Inconclusive saved results after injected numerical failure.
- An independently written drift test changes actual cable length before reproduction, requiring both the input/model identity and result comparisons to detect a difference while preserving the original assessment.

## Defects found and resolved during integration

The API replay test exposed a real provenance defect: integer defaults could serialize differently after Pydantic reloaded them as floats. Default validation now canonicalizes typed defaults; unchanged replay matches. This is identity normalization, not relaxed numerical acceptance.

The public example's phase-shifting transformer needed angle-aware initialization. Solver settings are now selected from model characteristics and saved in provenance. A separate restricted resistive reference retains flat initialization so a DC initializer does not divide by zero reactance. No electrical model values or analytical expected results were altered to conceal a failure.

## Meaning and limits

The second model is a public library example, not an independently measured or realistic German utility feeder. Comparing the wrapper's parameters with the same library factory establishes faithful loading, not independent validation of the solver.

HTTP creation success means a record was saved; the result can still contain violations or inconclusive cases. Finite demand samples do not establish a probability or continuous-domain guarantee. Exact replay equality is a software reproducibility check; it does not substitute for a tolerance-based comparison across solver versions.

This test run does not establish authentication, public deployment security, high-concurrency operation, fresh-machine installation, browser behavior, practitioner usefulness or VDE/TAB compliance. The service is intended for one local worker. Browser verification, if performed by the lead, is reported separately with its observed scope. Production hosting and robust backup/recovery are future work.

## Browser verification

The lead tested the actual FastAPI workspace through Chromium: ran the 11 kW EV case; selected house 5 and observed baseline/proposed voltage and its limit violation; changed active power to 5 kW and observed stale-input warnings; reran and observed mixed outcomes across demand samples; verified identical reproduction with a new immutable record; switched to the public four-bus model and calculated its results. The public fixture already violates selected voltage limits in its baseline, visible in the comparison table. JSON export was covered by API tests rather than a browser download. Mobile layout and assistive-technology testing remain unverified.

Final suite: 56 tests passed; one upstream test-client deprecation warning. The additional numerical-failure test checks that floating-point solver errors remain structured, inconclusive outcomes.
