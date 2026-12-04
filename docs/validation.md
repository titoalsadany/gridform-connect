# Analytical reference validation

Date: 2026-11-11. Scope: synthetic balanced three-phase, steady-state low-voltage connection study. Tests are written by a separate validation agent from the engine implementation agent. This separation is a software review practice, not independent professional certification.

## Independent analytical reference

`tests/test_physics_reference.py` builds a two-bus 400 V balanced circuit with a purely resistive line, R = 0.1 Ω per phase, no shunt, and a unity-power-factor constant-power load. For total load P and phase source voltage V_s = 400/√3:

\[
V_s=V_r+RI,\qquad P/3=V_rI
\]

Hence the normal high-voltage solution is:

\[
V_r=\frac{V_s+\sqrt{V_s^2-4RP/3}}{2},\quad
I=\frac{P}{3V_r},\quad P_{loss}=3I^2R.
\]

Three cases (0, 15 and 30 kW total three-phase load) compare voltage, current, loss and source power against these independently derived equations. Absolute tolerances: voltage 10⁻⁸ p.u., current 10⁻⁸ kA, active power 10⁻⁹ MW. These are numerical consistency tolerances for a tiny exact reference, not equipment accuracy or German regulatory tolerances.

The first fixture run failed because pandapower's automatic DC initialization divides by zero reactance. The corrected fixture uses flat initialization, matching the strictly resistive problem without modifying its physical parameters. The expected values and tolerances were unchanged. The corrected 24-test input/reference subset passed.

## Hand check in the app

More → Reference circuit (`POST /api/reference-circuit`, `src/gridform/reference.py`) solves one two-bus 400 V circuit with pandapower and with the textbook formulas I = P / (√3·U·cos φ) and ΔU ≈ √3·I·(R·cos φ + X·sin φ), and shows both side by side with a one-line diagram. Default case: 11 kW, 100 m, R = 0.206 Ω/km, X = 0.08 Ω/km, cos φ = 1.

| | Hand calculation | Solver | Difference |
|---|---|---|---|
| Current | 15.877 A | 15.900 A | +0.023 A (+0.14 %) |
| Voltage drop | 0.567 V (0.1416 %) | 0.567 V (0.1418 %) | +0.0009 V (+0.15 %) |
| Receiving voltage | - | 399.43 V (0.9986 p.u.) | - |
| Cable losses | - | 15.6 W | - |

The hand formula uses the sending voltage and ignores that the current rises as the receiving voltage drops, so the solver's drop is slightly larger; the gap grows with load and cable length. `tests/test_reference.py` pins this (current within 2 %, solver drop not below the hand drop, and the exact resistive two-bus formula of `tests/test_physics_reference.py`). The default resistance is an example value of the size of a 4×150 mm² aluminium cable, not a claim about a specific product.

## Verification boundaries

- Analytical comparison validates solver conventions, units and a restricted exact circuit. It does not independently validate every transformer model or a real feeder.
- Conservation is a necessary consistency check; two equally wrong inputs could still conserve power.
- Forced solver failure tests validate error handling. They do not demonstrate the frequency of real-world numerical failures.
- Uncertainty samples are selected deterministic cases. Their classification is not a probability, confidence interval, guarantee over all intermediate inputs, or formal robust-optimization proof.
- No OpenDSS/PowerFactory cross-solver result, utility model, measured feeder, full-year profile, phase imbalance, neutral conductor, protection, short-circuit, harmonics or VDE/TAB compliance has been verified in this analytical reference check.

## Next engineering gates

1. Match a small independently configured OpenDSS circuit, including transformer convention, load model and tap assumptions, and compare bus voltage and branch powers with predeclared tolerances.
2. Add a documented public benchmark with license/attribution and compare published or independently reproduced reference results.
3. Have an electrical-engineering lecturer or practicing planner review modeling scope and the report's language. Record findings and changes; do not call this certification.
4. Only then introduce operator-supplied data, richer uncertainty inputs and three-phase asymmetry, with tests for each new modeling capability.

## Final executed milestone

The complete suite passed: **39 tests**, recorded in `the current verification record in evidence/phase4-native-verification.md`. It covers analytical voltage/current/loss cases, power balance, PV/EV direction and units, repeated-run identity, caller immutability, baseline violations, invalid inputs and topology, finite-sample classification, and forced nonconvergence.

The first full run found one overly strict zero-request assertion: inserting a zero PQ element changed floating-point summation at approximately 10⁻¹⁴. The test now checks zero physical deltas within 10⁻⁹ (p.u. or loading percentage points as applicable) and power balance within 10⁻⁹ kW. Exact repeated-run identity is still checked. No solver result, input parameter, or expected classification was altered to make this pass.

Public command-line checks regenerated the EV, PV and mixed examples and confirmed exit code 2 with structured error JSON for negative power. See `evidence/cli-checks.json`. The tested package versions are in `requirements-tested.txt`. A fresh-machine installation was not exercised; dependency resolution and environment portability remain a separate verification step.
