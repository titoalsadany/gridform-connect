# PowerFactory 15.1.6 external acceptance observations

User performed imports and balanced AC load flow in PowerFactory 15.1.6 with automatic tap adjustment off on 2 December 2026. Values below are transcribed from their supplied screenshots/reports. The calculation output for test 03 was not supplied, though its calculated voltage was printed.

| Test | Quantity | PowerFactory | pandapower | Difference | Status |
| --- | --- | ---: | ---: | ---: | --- |
| 01 transformer load | Home voltage p.u. | 0.9829303 | 0.9829300717477396 | +0.0000002283 | within 0.0001 p.u. |
| 01 transformer load | Cable loading % | 44.85 | 44.84845138149303 | +0.00155 percentage points | rounded report |
| 01 transformer load | Transformer loading % | 21.26 | 21.26373327920553 | -0.00373 percentage points | rounded report |
| 02 solar export | Home voltage p.u. | 1.004221 | 1.0041685451211553 | +0.0000524549 | within 0.0001 p.u. |
| 02 solar export | Cable loading % | 15.54 | 15.47523876299855 | +0.06476 percentage points | within 0.1 percentage points; investigate physical current/rating |
| 03 fixed tap | Home voltage p.u. | 1.009016 | 1.0090154833197211 | +0.0000005167 | within 0.0001 p.u. |

Tests 01 and 02 converged in 2 and 1 iterations respectively. Test 02 report showed solar represented as -0.04 MW constant-PQ load and reverse power flow. Test 03 voltage confirms the fixed tap direction. Other buses, detailed currents, transformer loss, and complete SimBench city have not yet been compared independently.

## Reporting-convention hypothesis, not a closed finding

A later supplied narrative attributes test 02 to nominal-voltage versus actual-current loading definitions. The rounded observed 15.54% is consistent with that possibility but does not establish it. The available record lacks unrounded PowerFactory currents, apparent powers and the applicable rating/loading definition. Obtain these before marking the cause resolved; do not use a derived ratio to replace an observation. The voltage agreement remains demonstrated within the stated comparison tolerance.


## Native minimal diagram — user observation, 2 December 2026

The user supplied a screenshot of GF_Native_00_Minimal showing the native
single-line diagram and “DGS-Import successfully executed”. A subsequent
Busbars/Terminals report contains Home_400V and its connected load and cable.
The displayed home voltage is 1.00 p.u. (rounded), cable loading 5.98%,
and cable losses 0.02 kW (rounded).

This confirms successful import, visible native graphics and load-flow output
for the minimal case. Exact numerical agreement, graphical editing and larger
networks are not established by this rounded report. The user accepted this
as the first successful native import test; no further manual check is
required to record that outcome.
