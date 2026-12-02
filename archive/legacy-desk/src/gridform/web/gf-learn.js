// Learn lab content: every text in English with the German beside it.
// Pure data and markup; the app decides what the buttons do.
import { esc } from './gf-viz.js';

export const CHAPTERS = [
  { id: 'tour', en: 'How the tool works', de: 'So funktioniert das Werkzeug', n: '10 steps' },
  { id: 'words', en: 'Words you need', de: 'Begriffe, die man braucht', n: '29 terms' },
  { id: 'try', en: 'Try it yourself', de: 'Selbst ausprobieren', n: 'live' },
  { id: 'quiz', en: 'Test yourself', de: 'Wissen testen', n: '8 questions' },
  { id: 'pitch', en: 'Say it in an interview', de: 'Im Gespräch erklären', n: '5 answers' },
];

// go: where the "Show me" button leads (handled by the app).
export const STEPS = [
  { go: 'net', en: ['Pick a network', 'Choose the rural village (118 homes), the urban district (53 connection points) or the 5-house training street in the menu at the top left. Every network is a model: cables, a transformer, homes and existing solar.'],
    de: ['Netz auswählen', 'Oben links wählst du das Dorfnetz (118 Häuser), das Stadtnetz (53 Anschlusspunkte) oder die Übungsstraße mit 5 Häusern. Jedes Netz ist ein Modell: Kabel, ein Transformator, Häuser und vorhandene PV-Anlagen.'] },
  { go: 'requests', en: ['Load the connection requests', 'A request is one line: an id, the kind (EV charger or solar), the home number and the power in kW. The sample list loads by itself; “File › Upload requests” reads your own CSV or Excel file.'],
    de: ['Anschlussanfragen laden', 'Eine Anfrage ist eine Zeile: Kennung, Art (Wallbox oder PV), Hausnummer und Leistung in kW. Die Beispielliste lädt von selbst; mit „Datei › Anfragen hochladen“ liest das Werkzeug deine eigene CSV- oder Excel-Datei.'] },
  { go: 'requests', en: ['Choose how to check', '“Each alone” tests every request on the existing grid. “Arrival order” works like a grid operator: a request that fits is added to the grid before the next one is tested. “Auto-resolve” also solves what it can on its own: first one transformer tap step, then the largest power that still fits. It calculates its choice again before approving it.'],
    de: ['Prüfart wählen', '„Each alone“ prüft jede Anfrage einzeln im bestehenden Netz. „Arrival order“ arbeitet wie ein Netzbetreiber: Was passt, wird ins Netz übernommen, bevor die nächste Anfrage geprüft wird. „Auto-resolve“ löst zusätzlich selbstständig, was möglich ist: zuerst eine Stufe am Transformator, dann die größte Leistung, die noch passt. Die Wahl wird vor der Genehmigung erneut berechnet.'] },
  { go: 'why', en: ['Read the verdict', '● fits in every tested case, ◆ depends on how much the households draw, ▲ does not fit. The three tiles show the lowest voltage, the busiest cable and the transformer. “Why” names the element closest to its limit and the margin that is left.'],
    de: ['Ergebnis lesen', '● passt in jedem geprüften Fall, ◆ hängt von der Haushaltslast ab, ▲ passt nicht. Die drei Kacheln zeigen die niedrigste Spannung, das am stärksten ausgelastete Kabel und den Transformator. „Why“ nennt das Betriebsmittel, das seiner Grenze am nächsten ist, und die verbleibende Reserve.'] },
  { go: 'fixes', en: ['Look at the fixes', 'For a request that does not fit, the tool calculates options: limit the power, dim the charger to 4.2 kW (§14a), let the solar inverter absorb reactive power, lay a second cable, or move the transformer tap. Each option is its own set of power-flow studies, not a guess.'],
    de: ['Lösungen ansehen', 'Passt eine Anfrage nicht, berechnet das Werkzeug Möglichkeiten: Leistung begrenzen, Wallbox auf 4,2 kW dimmen (§ 14a), Blindleistung am PV-Wechselrichter, ein zweites Kabel verlegen oder den Stufenschalter des Transformators verstellen. Jede Möglichkeit ist eine eigene Lastflussrechnung, keine Schätzung.'] },
  { go: 'day', en: ['Simulate a whole day', 'The “Day” tab runs 96 quarter-hours with real-style load and solar profiles. It shows when a limit would be broken and for how long. The control loop then dims or curtails only in those quarter-hours and calculates the day again until nothing is left. You can add a battery and let demand grow.'],
    de: ['Einen ganzen Tag simulieren', 'Der Reiter „Day“ rechnet 96 Viertelstunden mit realitätsnahen Last- und PV-Profilen. Er zeigt, wann und wie lange eine Grenze verletzt würde. Die Regelschleife dimmt oder regelt nur in diesen Viertelstunden ab und rechnet den Tag neu, bis nichts mehr übrig ist. Du kannst einen Batteriespeicher ergänzen und die Last wachsen lassen.'] },
  { go: 'capacity', en: ['Open the capacity map', 'For every home the map shows the largest single new device that still fits. Tall green pillars are strong points; short red ones are weak. Click a home and test 11 kW, 22 kW or solar directly.'],
    de: ['Kapazitätskarte öffnen', 'Die Karte zeigt für jedes Haus das größte einzelne neue Gerät, das noch passt. Hohe grüne Säulen sind starke Punkte, kurze rote sind schwache. Klick auf ein Haus und prüfe 11 kW, 22 kW oder PV direkt.'] },
  { go: 'grid', en: ['Check the data and the validation', '“Grid data” shows where the network comes from and every change made on import. The validation table runs the same checks on three networks: power is conserved, a second algorithm agrees, an independent calculation agrees.'],
    de: ['Daten und Validierung prüfen', '„Grid data“ zeigt die Herkunft des Netzes und jede Änderung beim Import. Die Validierungstabelle führt dieselben Prüfungen in drei Netzen aus: Leistungsbilanz stimmt, ein zweites Verfahren stimmt überein, eine unabhängige Rechnung stimmt überein.'] },
  { go: 'net', en: ['Import your own network', 'In the network menu, “Import a network…” reads a pandapower file (JSON or Excel). The data check cleans what is safe to clean, lists every change and refuses what it cannot trust, with the reason.'],
    de: ['Eigenes Netz importieren', 'Im Netzmenü liest „Import a network…“ eine pandapower-Datei (JSON oder Excel). Die Datenprüfung bereinigt, was sicher bereinigt werden kann, listet jede Änderung auf und lehnt mit Begründung ab, was nicht vertrauenswürdig ist.'] },
  { go: 'requests', en: ['Export the report', '“Export Excel” writes four sheets: Summary, Voltages, Cable loading and Assumptions. Values outside a limit are marked red.'],
    de: ['Bericht exportieren', '„Export Excel“ schreibt vier Blätter: Zusammenfassung, Spannungen, Kabelauslastung und Annahmen. Werte außerhalb einer Grenze sind rot markiert.'] },
];

// show: what the 3D view highlights (handled by the app).
export const GLOSSARY = [
  { g: 'The grid', de_g: 'Das Netz', items: [
    { en: 'Low voltage (LV)', de: 'Niederspannung (NS)', show: 'all', t: 'The last part of the grid: 400 V between phases, 230 V at a socket. Homes connect here.', d: 'Der letzte Teil des Netzes: 400 V zwischen den Leitern, 230 V an der Steckdose. Hier sind Haushalte angeschlossen.' },
    { en: 'Medium voltage (MV)', de: 'Mittelspannung (MS)', show: 'station', t: 'The level above, here 20 kV. It feeds the local substation.', d: 'Die Ebene darüber, hier 20 kV. Sie speist die Ortsnetzstation.' },
    { en: 'Substation / transformer', de: 'Ortsnetzstation / Transformator', show: 'station', t: 'Steps 20 kV down to 400 V for the whole neighbourhood. Its size in kVA says how much it can carry.', d: 'Setzt 20 kV auf 400 V für das ganze Gebiet herab. Die Größe in kVA sagt, wie viel Leistung sie übertragen kann.' },
    { en: 'Busbar', de: 'Sammelschiene', show: 'station', t: 'The metal bar in the substation where all feeders start.', d: 'Die Schiene in der Station, an der alle Abgänge beginnen.' },
    { en: 'Feeder', de: 'Abgang / Strang', show: 'feeder', t: 'One cable route leaving the substation with a row of homes on it. Like one water pipe serving a street.', d: 'Eine Kabelstrecke ab der Station mit einer Reihe von Häusern. Wie ein Wasserrohr, das eine Straße versorgt.' },
    { en: 'Cable / line', de: 'Kabel / Leitung', show: 'feeder', t: 'Carries the current. Longer and thinner means more voltage lost and less current allowed.', d: 'Führt den Strom. Länger und dünner bedeutet mehr Spannungsfall und weniger zulässigen Strom.' },
    { en: 'Connection point (bus, node)', de: 'Netzanschlusspunkt (Knoten)', show: 'home', t: 'The point where a home is joined to the cable. Every calculation gives a voltage for each one.', d: 'Der Punkt, an dem ein Haus an das Kabel angeschlossen ist. Jede Rechnung liefert für jeden Knoten eine Spannung.' },
    { en: 'Radial network', de: 'Strahlennetz', show: 'all', t: 'A tree: power has exactly one way from the substation to each home. No loops.', d: 'Ein Baum: Der Strom hat genau einen Weg von der Station zu jedem Haus. Keine Ringe.' },
  ] },
  { g: 'Voltage and power', de_g: 'Spannung und Leistung', items: [
    { en: 'Voltage in p.u.', de: 'Spannung in p.u. (bezogene Größe)', show: 'far', t: '1.00 p.u. is exactly the nominal voltage. 0.90 p.u. is 10 % below it, about 360 V instead of 400 V.', d: '1,00 p.u. ist genau die Nennspannung. 0,90 p.u. liegt 10 % darunter, etwa 360 V statt 400 V.' },
    { en: 'Voltage band', de: 'Spannungsband', show: 'far', t: 'The allowed range. This tool uses ±10 % (0.90 to 1.10 p.u.) as in EN 50160.', d: 'Der zulässige Bereich. Dieses Werkzeug nutzt ±10 % (0,90 bis 1,10 p.u.) wie in EN 50160.' },
    { en: 'Voltage drop', de: 'Spannungsfall', show: 'far', t: 'Every metre of cable costs voltage when power is drawn. The far end of a long feeder is lowest.', d: 'Jeder Meter Kabel kostet Spannung, wenn Leistung bezogen wird. Am Ende eines langen Strangs ist sie am niedrigsten.' },
    { en: 'Voltage rise', de: 'Spannungsanhebung', show: 'pv', t: 'Solar feeding in pushes the voltage up instead of down, most at the far end.', d: 'PV-Einspeisung hebt die Spannung an, statt sie zu senken, am stärksten am Strangende.' },
    { en: 'Load', de: 'Last / Verbraucher', show: 'home', t: 'Anything that takes power: a household, a wallbox, a heat pump.', d: 'Alles, was Leistung bezieht: Haushalt, Wallbox, Wärmepumpe.' },
    { en: 'Generation / feed-in', de: 'Erzeugung / Einspeisung', show: 'pv', t: 'Anything that puts power into the grid, here rooftop solar (PV).', d: 'Alles, was Leistung ins Netz liefert, hier PV-Dachanlagen.' },
    { en: 'Active, reactive, apparent power', de: 'Wirk-, Blind-, Scheinleistung', show: null, t: 'kW does the work. kvar swings back and forth and only loads the cables. kVA is both together and is what equipment must carry.', d: 'kW verrichtet die Arbeit. kvar pendelt hin und her und belastet nur die Kabel. kVA ist beides zusammen und das, was Betriebsmittel tragen müssen.' },
    { en: 'Power factor cos φ', de: 'Leistungsfaktor cos φ', show: null, t: 'Share of apparent power that is active power. A solar inverter at cos φ 0.90 absorbs reactive power to hold its own voltage down.', d: 'Anteil der Wirkleistung an der Scheinleistung. Ein Wechselrichter mit cos φ 0,90 nimmt Blindleistung auf und senkt so seine Spannung.' },
    { en: 'Loading', de: 'Auslastung', show: 'feeder', t: 'Current as a share of what a cable or transformer may carry. Above 100 % it overheats.', d: 'Strom im Verhältnis zum zulässigen Strom eines Kabels oder Transformators. Über 100 % wird es zu warm.' },
  ] },
  { g: 'The study', de_g: 'Die Netzberechnung', items: [
    { en: 'Power-flow calculation', de: 'Lastflussrechnung', show: 'all', t: 'Solves all voltages and currents of the network at once for one moment. pandapower does this with the Newton-Raphson method.', d: 'Berechnet alle Spannungen und Ströme des Netzes gleichzeitig für einen Zeitpunkt. pandapower nutzt dafür das Newton-Raphson-Verfahren.' },
    { en: 'Worst case', de: 'Auslegungsfall', show: null, t: 'The moment that stresses the grid most. Two are tested: high load without solar, and low load with strong solar.', d: 'Der Zeitpunkt, der das Netz am stärksten belastet. Zwei werden geprüft: Starklast ohne PV und Schwachlast mit hoher Einspeisung.' },
    { en: 'Coincidence factor', de: 'Gleichzeitigkeitsfaktor', show: null, t: 'Not everyone peaks at the same time. The real peak of a village is far below the sum of all individual peaks.', d: 'Nicht alle haben ihre Spitze gleichzeitig. Die tatsächliche Spitze eines Dorfes liegt weit unter der Summe aller Einzelspitzen.' },
    { en: 'Hosting capacity', de: 'Aufnahmefähigkeit (Hosting Capacity)', show: 'far', t: 'How much new load or solar one point can take before a limit breaks.', d: 'Wie viel neue Last oder PV ein Punkt aufnehmen kann, bevor eine Grenze verletzt wird.' },
    { en: 'Connection request', de: 'Netzanschlussanfrage', show: 'home', t: 'A customer asks to connect a device. Wallboxes above 12 kVA need approval (NAV §19(2)); smaller ones are only registered.', d: 'Ein Kunde möchte ein Gerät anschließen. Wallboxen über 12 kVA brauchen eine Zustimmung (NAV § 19 Abs. 2), kleinere werden nur angemeldet.' },
    { en: 'Time series', de: 'Zeitreihe', show: null, t: 'Many power flows in a row, here 96 quarter-hours of one day, to see when and how long a problem lasts.', d: 'Viele Lastflussrechnungen hintereinander, hier 96 Viertelstunden eines Tages, um zu sehen, wann und wie lange ein Problem besteht.' },
    { en: 'Benchmark network', de: 'Benchmarknetz', show: 'all', t: 'A realistic but invented network for testing methods. SimBench is the German standard set. Not a real operator’s grid.', d: 'Ein realistisches, aber erfundenes Netz zum Testen von Verfahren. SimBench ist der deutsche Standardsatz. Kein echtes Betreibernetz.' },
  ] },
  { g: 'Measures', de_g: 'Maßnahmen', items: [
    { en: 'Dimming under §14a', de: 'Netzorientierte Steuerung nach § 14a EnWG', show: null, t: 'The operator may reduce a controllable device for a while, but never below 4.2 kW.', d: 'Der Netzbetreiber darf eine steuerbare Verbrauchseinrichtung zeitweise reduzieren, aber nie unter 4,2 kW.' },
    { en: 'Curtailment', de: 'Abregelung', show: 'pv', t: 'Reducing solar output for the few moments it would push the voltage too high.', d: 'PV-Leistung für die wenigen Momente reduzieren, in denen sie die Spannung zu stark anheben würde.' },
    { en: 'Tap changer', de: 'Stufenschalter', show: 'station', t: 'Shifts the transformer’s output voltage in steps of 2.5 %. Helps one worst case and costs margin in the other.', d: 'Verschiebt die Ausgangsspannung des Transformators in Stufen von 2,5 %. Hilft in einem Auslegungsfall und kostet Reserve im anderen.' },
    { en: 'Grid reinforcement', de: 'Netzverstärkung / Netzausbau', show: 'feeder', t: 'A second or thicker cable, or a bigger transformer. Solves the problem for good but costs money and time.', d: 'Ein zweites oder dickeres Kabel oder ein größerer Transformator. Löst das Problem dauerhaft, kostet aber Geld und Zeit.' },
    { en: 'Battery storage', de: 'Batteriespeicher', show: null, t: 'Shifts energy in time: fills when the grid is relaxed, supplies when it is stressed.', d: 'Verschiebt Energie zeitlich: lädt, wenn das Netz entspannt ist, und liefert, wenn es belastet ist.' },
  ] },
];

export const QUIZ = [
  { q: 'Everyone in the street is cooking and charging. Where is the voltage lowest?', dq: 'Alle in der Straße kochen und laden. Wo ist die Spannung am niedrigsten?',
    a: ['At the substation', 'At the far end of the longest feeder', 'It is the same everywhere'], ok: 1,
    why: 'Each metre of cable loses voltage, so the far end adds up the most.', dwhy: 'Jeder Meter Kabel kostet Spannung, am Strangende summiert sich das am stärksten.' },
  { q: 'What does 0.889 p.u. mean on a 400 V grid?', dq: 'Was bedeutet 0,889 p.u. im 400-V-Netz?',
    a: ['About 356 V: below the 0.90 limit', 'About 889 V: far too high', 'Exactly 400 V'], ok: 0,
    why: '0.889 × 400 V ≈ 356 V, which is 1.1 points under the 0.90 p.u. limit.', dwhy: '0,889 × 400 V ≈ 356 V, das sind 1,1 Punkte unter der Grenze von 0,90 p.u.' },
  { q: 'A sunny noon with little demand. What does rooftop solar do to the voltage?', dq: 'Sonniger Mittag mit wenig Verbrauch. Was macht die PV mit der Spannung?',
    a: ['Lowers it', 'Raises it', 'Nothing'], ok: 1,
    why: 'Power flows back towards the substation and lifts the voltage, most at the far end.', dwhy: 'Die Leistung fließt zurück zur Station und hebt die Spannung an, am stärksten am Strangende.' },
  { q: 'A customer wants a 22 kW wallbox. What applies in Germany?', dq: 'Ein Kunde möchte eine 22-kW-Wallbox. Was gilt in Deutschland?',
    a: ['Only registration', 'Approval by the grid operator, because it is above 12 kVA', 'Nothing at all'], ok: 1,
    why: 'NAV §19(2): above 12 kVA the operator must agree first.', dwhy: 'NAV § 19 Abs. 2: Über 12 kVA muss der Netzbetreiber vorher zustimmen.' },
  { q: 'Under §14a the operator dims a charger. What is the least it keeps?', dq: 'Nach § 14a dimmt der Netzbetreiber eine Wallbox. Wie viel bleibt mindestens?',
    a: ['0 kW', '4.2 kW', '11 kW'], ok: 1,
    why: '4.2 kW is the guaranteed minimum, so charging always continues.', dwhy: '4,2 kW sind garantiert, das Laden geht also immer weiter.' },
  { q: 'Why does the day simulation often look easier than the static worst-case check?', dq: 'Warum sieht die Tagessimulation oft entspannter aus als die statische Prüfung?',
    a: ['The day simulation is wrong', 'Households do not all peak at the same time', 'Cables are stronger during the day'], ok: 1,
    why: 'Coincidence: the measured-style village peak is well below the sum of all individual peaks.', dwhy: 'Gleichzeitigkeit: Die realitätsnahe Dorfspitze liegt deutlich unter der Summe aller Einzelspitzen.' },
  { q: 'Many 22 kW chargers in the urban district. What gives up first there?', dq: 'Viele 22-kW-Wallboxen im Stadtnetz. Was kommt dort zuerst an die Grenze?',
    a: ['The voltage, as in the village', 'The cable loading', 'Nothing'], ok: 1,
    why: 'Urban cables are short, so voltage holds; the current in the first cable section reaches 100 % first.', dwhy: 'Stadtkabel sind kurz, die Spannung hält; der Strom im ersten Kabelabschnitt erreicht zuerst 100 %.' },
  { q: 'Two wallboxes each fit when tested alone. Is it safe to approve both?', dq: 'Zwei Wallboxen passen jeweils einzeln. Darf man beide einfach genehmigen?',
    a: ['Yes, always', 'Not without checking them together: on one feeder they add up', 'No, never'], ok: 1,
    why: 'That is what “Arrival order” is for: the second is tested with the first already in the grid.', dwhy: 'Dafür gibt es „Arrival order“: Die zweite wird geprüft, während die erste schon im Netz ist.' },
];

export const PITCH = [
  { q: 'What does your tool do?', dq: 'Was macht Ihr Werkzeug?',
    en: 'It checks connection requests for wallboxes and solar on a low-voltage network. For each request it runs power-flow studies in the two worst cases, shows the element closest to its limit, and calculates measures such as a power limit, §14a dimming or a second cable.',
    de: 'Es prüft Anschlussanfragen für Wallboxen und PV-Anlagen in einem Niederspannungsnetz. Für jede Anfrage rechnet es Lastflüsse in den zwei Auslegungsfällen, zeigt das Betriebsmittel, das seiner Grenze am nächsten ist, und berechnet Maßnahmen wie Leistungsbegrenzung, Dimmung nach § 14a oder ein Parallelkabel.' },
  { q: 'Is that real grid data?', dq: 'Sind das echte Netzdaten?',
    en: 'No. I use SimBench benchmark networks: realistic German low-voltage structures made for research. Real operator data is confidential. The tool can import a pandapower model, so it could run on a real network with permission.',
    de: 'Nein. Ich nutze SimBench-Benchmarknetze: realistische deutsche Niederspannungsstrukturen für die Forschung. Echte Betreiberdaten sind vertraulich. Das Werkzeug kann ein pandapower-Modell importieren und könnte so mit Erlaubnis auf einem echten Netz laufen.' },
  { q: 'How do you know the results are right?', dq: 'Woher wissen Sie, dass die Ergebnisse stimmen?',
    en: 'Three ways: the power balance closes to a fraction of a watt, pandapower’s backward/forward sweep gives the same voltages as Newton-Raphson, and a short sweep I wrote myself in numpy agrees to the fourth decimal. The same checks pass on three different networks, and there are over 90 automated tests.',
    de: 'Auf drei Arten: Die Leistungsbilanz geht bis auf Bruchteile eines Watts auf, das Vorwärts-Rückwärts-Verfahren von pandapower liefert dieselben Spannungen wie Newton-Raphson, und ein kurzes eigenes Verfahren in numpy stimmt bis zur vierten Nachkommastelle überein. Dieselben Prüfungen bestehen in drei verschiedenen Netzen, dazu kommen über 90 automatische Tests.' },
  { q: 'What did you learn from the day simulation?', dq: 'Was haben Sie aus der Tagessimulation gelernt?',
    en: 'That the static check is deliberately conservative. In the village the peak of the year is well below the sum of the individual peaks, so a charger that fails the worst case may only be a problem for a few quarter-hours, and dimming in exactly those quarter-hours is enough.',
    de: 'Dass die statische Prüfung bewusst konservativ ist. Im Dorfnetz liegt die Jahresspitze deutlich unter der Summe der Einzelspitzen. Eine Wallbox, die im Auslegungsfall nicht passt, ist oft nur für wenige Viertelstunden ein Problem, und Dimmen genau in diesen Viertelstunden reicht.' },
  { q: 'What are the limits of your model?', dq: 'Wo sind die Grenzen Ihres Modells?',
    en: 'It is balanced three-phase, so it does not see single-phase imbalance. There is no protection or short-circuit study, and the ±10 % band is a study setting. It is a learning and screening tool, not a connection approval.',
    de: 'Es rechnet symmetrisch dreiphasig und sieht daher keine einphasige Unsymmetrie. Es gibt keine Schutz- oder Kurzschlussberechnung, und das ±10-%-Band ist eine Studieneinstellung. Es ist ein Lern- und Vorprüfwerkzeug, keine Anschlusszusage.' },
];

const pair = (en, de, both, cls = '') => `<p class="${cls}">${esc(en)}</p>${both ? `<p class="de ${cls}" lang="de"><span class="de-tag" aria-hidden="true">DE</span>${esc(de)}</p>` : ''}`;

export function chapterList(active) {
  return `<ol class="queue chapters" aria-label="Chapters">${CHAPTERS.map((c, i) => `<li style="--i:${i}"><button class="req" data-act="chapter" data-v="${c.id}" aria-selected="${c.id === active}">
    <span class="g mu" aria-hidden="true">${i + 1}</span>
    <span class="req-main"><span class="req-t">${esc(c.en)}</span><span class="req-m" lang="de">${esc(c.de)}</span></span>
    <span class="req-r"><span class="num mu">${esc(c.n)}</span></span></button></li>`).join('')}</ol>`;
}

export function tour(both) {
  return `<ol class="steps">${STEPS.map((s, i) => `<li><span class="step-n num">${String(i + 1).padStart(2, '0')}</span><div class="step-b">
    <h3>${esc(s.en[0])}${both ? ` <span class="de-inline" lang="de">· ${esc(s.de[0])}</span>` : ''}</h3>
    ${pair(s.en[1], s.de[1], both)}
    <button class="lnk" data-act="goto" data-v="${s.go}">Show me →</button></div></li>`).join('')}</ol>`;
}

export function words(both, open) {
  return GLOSSARY.map((group, gi) => `<div class="sub-h">${esc(group.g)}${both ? ` · <span lang="de">${esc(group.de_g)}</span>` : ''}</div>
  <div class="terms">${group.items.map((t, ti) => { const id = `${gi}-${ti}`, on = open === id; return `<div class="term ${on ? 'on' : ''}">
    <button class="term-h" data-act="term" data-v="${id}" aria-expanded="${on}"><span class="term-en">${esc(t.en)}</span><span class="term-de" lang="de">${esc(t.de)}</span></button>
    ${on ? `<div class="term-b">${pair(t.t, t.d, both)}${t.show ? '<span class="mu small">Highlighted in the 3D view.</span>' : ''}</div>` : ''}</div>`; }).join('')}</div>`).join('');
}

export function quiz(both, answers) {
  const done = QUIZ.filter((_, i) => answers[i] !== undefined).length, right = QUIZ.filter((q, i) => answers[i] === q.ok).length;
  return `<p class="lead">${done ? `<span class="num">${right} of ${done}</span> right so far.` : 'Pick an answer. You see at once whether it is right, and why.'}</p>
  <ol class="quiz">${QUIZ.map((q, i) => { const got = answers[i]; return `<li><p class="quiz-q">${esc(q.q)}</p>${both ? `<p class="de" lang="de"><span class="de-tag" aria-hidden="true">DE</span>${esc(q.dq)}</p>` : ''}
    <div class="quiz-a">${q.a.map((a, k) => `<button class="btn ${got === undefined ? '' : k === q.ok ? 'right' : got === k ? 'wrong' : ''}" data-act="answer" data-v="${i}:${k}" ${got === undefined ? '' : 'disabled'}>${got !== undefined && k === q.ok ? '● ' : got === k ? '▲ ' : ''}${esc(a)}</button>`).join('')}</div>
    ${got === undefined ? '' : `<div class="quiz-w ${got === q.ok ? 'ok' : 'check'}">${got === q.ok ? 'Right.' : 'Not quite.'} <span>${esc(q.why)}</span>${both ? `<span class="de" lang="de"> ${esc(q.dwhy)}</span>` : ''}</div>`}</li>`; }).join('')}</ol>
  ${done ? '<button class="btn" data-act="quizreset">Start again</button>' : ''}`;
}

export function pitch(both) {
  return `<p class="lead">Short answers in your own project’s words. Read them aloud once.</p>
  ${PITCH.map((p) => `<div class="card"><div class="eyebrow">${esc(p.q)}${both ? ` · <span lang="de">${esc(p.dq)}</span>` : ''}</div>${pair(p.en, p.de, both)}</div>`).join('')}`;
}

export const termById = (id) => { const [g, t] = id.split('-').map(Number); return GLOSSARY[g]?.items[t]; };
