# City native export comparison worksheet

External status: pending; no observed values supplied for this candidate.

Selected version: 4; step: 4; operating cases: 24.

Start with the minimal diagram pack before this city bundle.

| Case | Scenario | Load multiplier | Expected voltage range p.u. | Observed range | Verdict |
| --- | --- | ---: | --- | --- | --- |
| case_01.dgs | high_demand | 0.7 | 0.923973116–0.965000000 | pending | pending |
| case_24.dgs | low_demand_high_wind | 1.0 | 1.045046218–1.055000000 | pending | pending |

For full acceptance compare every bus voltage, terminal current, transformer loading and network loss with the corresponding expected JSON, preserving element names and expanded parallel-line aggregation. Use the predeclared tolerances in docs/development.md; rounded summaries alone do not close this gate. Record import warnings, solver settings and diagram editability.
