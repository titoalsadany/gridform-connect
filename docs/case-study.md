Historical milestone document. Current status and supported claims: [Phase 4 acceptance board](phase4-review.md), [Project overview](project-overview.html), and [Research & Evidence](research-evidence.html). Earlier screen names, study numbers and test counts are not current release acceptance.

# GRIDFORM Connect: case study

Mohamed Khaled, electrical engineering, Universität Duisburg-Essen. Portfolio project for working-student roles in grid planning.

## Problem

A home owner wants a 22 kW EV charger or a solar system. Can the local low-voltage grid take it without leaving the voltage band or overloading cables and fuses? Planners answer this many times a year, one request at a time.

## Approach

Use a real power-flow solver (pandapower), not a formula. Test the request in the worst cases, show the closest limit, and when it fails, calculate what would fix it. Use public benchmark grids (SimBench), because real grid data is not available to a student. State every assumption next to the result.

## What was built

A browser tool with a Python and FastAPI backend. It checks single requests and whole request lists, maps hosting capacity, simulates a day with §14a EnWG dimming and a battery, screens a full year, applies VDE-AR-N 4105 rules and an IEC 60909 short-circuit check, compares reinforcement options by cost, and writes a one-page PDF. A validation table compares the solver with a second algorithm and an independent calculation on three networks.

## Three findings

1. **The worst-case check is conservative.** In the rural village, the highest demand of the year is 43 % of the sum of the rated peaks. Assuming all peaks at once overstates the load.
2. **Single-phase connection matters.** A 4.6 kW single-phase charger at the farthest village home drops the loaded phase to 0.885 p.u. The same power three-phase stays at 0.902 p.u. The limit is 0.90 p.u.
3. **The cheap fix can be enough.** For a 22 kW charger at that home, a transformer tap step (300 € planning assumption) grants full power. A second cable under the same cost assumptions is about 57,500 €.

## Planning all requests together

Grid operators receive requests one at a time, but a street often has several. Handled one by one in arrival order, each request takes the cheapest fix for itself. Planned together, one measure can serve several requests.

- **Example (five-house training street):** two 11 kW chargers at houses 4 and 5. One by one: 86,400 €. Planned together: one second cable serving both, 48,000 €. The search checks every candidate set of measures with a full power flow of all requests together.
- **Growth screening (rural village, 11 kW chargers, 5 random draws per level):** without action the limits first break at 10 % adoption (12 chargers), and the first limit is low voltage. A greedy reinforcement kept every draw within limits for a median of 300 € at 10 % and 18,300 € at 50 %. The urban grid held up to 50 % in every draw; its closest limit was low voltage at 0.913 p.u.
- **A limit of the method:** a simultaneity factor averages the chargers, so in this screening §14a dimming changes nothing. Dimming has to be judged with the time series, where coincident peaks are visible.

All costs are planning assumptions. Reinforcement in the growth screening is a feasible plan, not a proven cheapest one.

## The SimBench future scenarios

SimBench ships each grid in three years: today, 2024 and 2034. The cables and the transformer stay the same; only devices are added (the 2034 village: 17 chargers, 18 heat pumps, 27 solar systems, 16 batteries). GRIDFORM checks every request against all six SimBench study cases. Highest transformer loading of the existing grid, before any request, in the high-demand case at nominal demand:

| Network | Today | 2024 | 2034 |
|---|---|---|---|
| Rural village (400 kVA) | 97 % | 145 % | 169 % |
| Urban district (630 kVA) | 81 % | 82 % | 116 % |

The request list in the app checks at 70 to 90 % of the SimBench peak demand, so it shows lower figures (the 2034 village: about 150 % at 90 %); the conclusion is the same. So in the 2024 and 2034 village, every new request fails, and the request is not the cause. The tool now says "the grid already breaks this limit before the request" instead of blaming the request. For a planner the real question there is the transformer, not the charger.

## What I would do next

- Exchange networks with PowerFactory and CGMES, and cross-check results against a commercial tool.
- Replace the stated assumptions (zero-sequence data, upstream fault level, fuse sizes, costs) with real operator data.
- Add heat pumps to the growth scenarios and run the joint planner on real feeder data.

## Limits

The networks are benchmarks, not a real grid. Results are not a binding statement by any grid operator.

## Deutsch

# GRIDFORM Connect: Fallstudie

Mohamed Khaled, Elektrotechnik, Universität Duisburg-Essen. Portfolio-Projekt für Werkstudentenstellen in der Netzplanung.

### Problem

Ein Hausbesitzer möchte eine Ladeeinrichtung mit 22 kW oder eine Solaranlage anschließen. Hält das örtliche Niederspannungsnetz das aus, ohne das Spannungsband zu verlassen und ohne Kabel oder Sicherungen zu überlasten? Netzplaner beantworten diese Frage jedes Jahr sehr oft, Anfrage für Anfrage.

### Vorgehen

Die Netzanschlussprüfung nutzt einen echten Lastfluss-Solver (pandapower) statt einer Faustformel. Die Anfrage wird in den ungünstigsten Fällen geprüft, die engste Grenze wird angezeigt. Wenn die Prüfung scheitert, berechnet das Tool, was helfen würde. Als Daten dienen öffentliche Benchmark-Netze (SimBench), weil einem Studenten keine echten Netzdaten vorliegen. Jede Annahme steht neben dem Ergebnis.

### Was entstanden ist

Ein Browser-Tool mit Python- und FastAPI-Backend. Es prüft einzelne Anfragen und ganze Anfragelisten, zeigt die Aufnahmefähigkeit des Netzes, simuliert einen Tag mit Dimmung nach §14a EnWG und Batterie, untersucht ein ganzes Jahr, wendet Regeln der VDE-AR-N 4105 an, prüft den Kurzschluss nach IEC 60909, vergleicht Netzverstärkungen nach Kosten und erstellt einen PDF-Bericht auf einer Seite. Eine Validierungstabelle vergleicht den Solver in drei Netzen mit einem zweiten Algorithmus und einer unabhängigen Rechnung.

### Drei Ergebnisse

1. **Die Worst-Case-Prüfung ist konservativ.** Im ländlichen Dorfnetz beträgt der höchste Bedarf des Jahres 43 % der Summe der Nennspitzen. Wer alle Spitzen gleichzeitig annimmt, überschätzt die Last.
2. **Der einphasige Anschluss zählt.** Eine einphasige Ladeeinrichtung mit 4,6 kW am entferntesten Haus des Dorfes senkt die belastete Phase auf 0,885 p.u. Dieselbe Leistung dreiphasig bleibt bei 0,902 p.u. Die Grenze liegt bei 0,90 p.u.
3. **Die günstige Lösung kann reichen.** Für eine Ladeeinrichtung mit 22 kW an diesem Haus ermöglicht eine Stufe am Stufenschalter des Transformators (300 € Planungsannahme) die volle Leistung. Ein zweites Kabel kostet unter denselben Kostenannahmen etwa 57.500 €.

### Alle Anträge gemeinsam planen

Netzbetreiber erhalten Anträge einzeln, in einer Straße kommen aber oft mehrere zusammen. Einzeln in Eingangsreihenfolge bearbeitet, nimmt jeder Antrag die günstigste Lösung für sich. Gemeinsam geplant kann eine Maßnahme mehrere Anträge versorgen.

- **Beispiel (Übungsstraße mit fünf Häusern):** zwei 11-kW-Ladeeinrichtungen an Haus 4 und 5. Einzeln: 86.400 €. Gemeinsam: ein zweites Kabel für beide, 48.000 €.
- **Wachstum (ländliches Netz, 11 kW, 5 Zufallsziehungen je Stufe):** ohne Maßnahme werden die Grenzen ab 10 % Verbreitung überschritten, zuerst die Spannung. Eine schrittweise Verstärkung hielt alle Ziehungen im Median für 300 € bei 10 % und 18.300 € bei 50 %. Das städtische Netz hielt bis 50 % in jeder Ziehung.
- **Grenze der Methode:** Ein Gleichzeitigkeitsfaktor mittelt die Ladevorgänge, deshalb ändert die Steuerung nach §14a EnWG in dieser Abschätzung nichts. Sie muss mit der Zeitreihe bewertet werden.

Alle Kosten sind Planungsannahmen.

### Die SimBench-Zukunftsszenarien

SimBench liefert jedes Netz in drei Jahren: heute, 2024 und 2034. Kabel und Transformator bleiben gleich, nur Geräte kommen hinzu (Dorf 2034: 17 Ladeeinrichtungen, 18 Wärmepumpen, 27 PV-Anlagen, 16 Batterien). GRIDFORM prüft jeden Antrag in allen sechs SimBench-Studienfällen. Höchste Transformatorauslastung des bestehenden Netzes, vor jedem Antrag, im Starklastfall bei Nennbedarf:

| Netz | Heute | 2024 | 2034 |
|---|---|---|---|
| Ländliches Dorf (400 kVA) | 97 % | 145 % | 169 % |
| Städtisches Netz (630 kVA) | 81 % | 82 % | 116 % |

Die Antragsliste in der App prüft bei 70 bis 90 % der SimBench-Spitzenlast und zeigt daher kleinere Werte (Dorf 2034: etwa 150 % bei 90 %); die Aussage bleibt gleich. Im Dorf 2024 und 2034 scheitert daher jeder neue Antrag, ohne dass er die Ursache ist. Das Werkzeug sagt jetzt „das Netz verletzt diese Grenze schon vor dem Antrag" statt den Antrag verantwortlich zu machen. Für die Planung ist dort der Transformator die eigentliche Frage, nicht die Ladeeinrichtung.

### Nächste Schritte

- Netzaustausch mit PowerFactory und CGMES sowie ein Abgleich mit einem kommerziellen Programm.
- Die genannten Annahmen (Nullsystemdaten, vorgelagerte Kurzschlussleistung, Sicherungsgrößen, Kosten) durch echte Netzbetreiberdaten ersetzen.

### Grenzen

Die Netze sind Benchmarks, kein reales Netz. Die Ergebnisse sind keine verbindliche Aussage eines Netzbetreibers.
