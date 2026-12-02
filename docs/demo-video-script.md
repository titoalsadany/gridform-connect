Historical milestone document. Current status and supported claims: [Phase 4 acceptance board](phase4-review.md), [Project overview](project-overview.html), and [Research & Evidence](research-evidence.html). Earlier screen names, study numbers and test counts are not current release acceptance.

# Demo video script (2 minutes)

Screen recording, browser at 1280 px wide. Start the server first (see README). Use the rural village network.

| Time | Show / click | Say (English) |
|---|---|---|
| 0:00-0:10 | Start page with the 3D village. | "GRIDFORM Connect answers one question: can this home get a new EV charger or solar system without overloading the low-voltage grid?" |
| 0:10-0:20 | Point at the network name. | "The grid is a SimBench benchmark network. It is public research data, not a real grid." |
| 0:20-0:40 | Load the sample request list and run the check. | "I load a list of connection requests. Each one is checked with a real power flow in pandapower, over high-demand and high-solar cases." |
| 0:40-0:55 | Switch between alone, arrival order and auto-resolve. | "Requests can be checked each alone, in arrival order, or auto-resolved: a tap step, then the largest power with reserve, or what blocks it." |
| 0:55-1:10 | Open a failing request and its fix options. | "For a failing request the tool calculates the fix. Every option is its own power-flow run, not a guess." |
| 1:10-1:25 | Open the rules view: single-phase check. | "VDE-AR-N 4105 rules: the 3 % voltage change, and single-phase connection with an unbalanced power flow. Three-phase can pass where single-phase fails." |
| 1:25-1:35 | Show hosting-capacity map or year screening. | "The map shows the largest device each connection point can take. The year view checks every quarter-hour of the profile year." |
| 1:35-1:50 | Download and open the one-page PDF report. | "Each request gets a one-page report, in English or German, with the verdict, the limiting value and the assumptions." |
| 1:50-2:00 | Open the validation table. | "Last, validation: power balance, a second algorithm, an independent calculation, and a reproducible hash, on three networks. Limits are listed in the README." |
