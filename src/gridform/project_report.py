"""The finished project: its results recomputed from the saved versions, as a PDF report and an Excel workbook.

results() walks the plan of one version. Each step is compared with the grid before it: the state of the version
that made the step against the version before that one (as gf-project.js stepGrid). A state without requests is
the zero-request study of its repairs; a state with requests is the joint check of every request at its decided
power (health.grid_check). Every study goes through health's cache.
"""
from datetime import date
import io

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from . import health
from .network import study_profile
from .report_pdf import ACCENT, COLOUR, MUTED, PANEL, RULE, _n, _p, _safe, _Status, _style

DIM_KW = 4.2   # planner.DIM_KW: what §14a dimming leaves an EV charger
VALUES = ("vmin", "vmax", "max_line_loading", "transformer_loading")
MAX_ROWS = 25  # problems listed in the PDF; the workbook has all of them

NETWORKS = {
    "simbench_rural3_v1": ("Village today", "Dorf heute"), "simbench_rural3_2024_v1": ("Village 2024", "Dorf 2024"),
    "simbench_rural3_2034_v1": ("Village 2034", "Dorf 2034"), "simbench_urban6_v1": ("City today", "Stadt heute"),
    "simbench_urban6_2024_v1": ("City 2024", "Stadt 2024"), "simbench_urban6_2034_v1": ("City 2034", "Stadt 2034"),
    "five_house_v1": ("Five-house demo", "Demo mit fünf Häusern"),
}
CASES_DE = {"high_demand": "Starklast", "high_generation": "Schwachlast, viel PV", "n1_high_demand": "Starklast (n-1)",
            "high_wind": "Starklast, viel Wind", "high_demand_high_pv": "Starklast, viel PV",
            "low_demand_high_wind": "Schwachlast, viel Wind"}

TEXT = {
    "en": {
        "title": "Grid project report", "project": "Project", "network": "Network", "assumption": "Load assumption",
        "version": "Version", "version_of": "{n} of {m}", "date": "Date", "app": "App version",
        "assumptions": {"default": "Default load range: the household-load range of the network's own study",
                        "stress": "Stress test: household load from 70 to 100 %, four samples"},
        "costs_note": "Costs are planning assumptions, not official prices.",
        "notice": "Preliminary study on a public benchmark network, not a real grid. Not a binding statement by a grid operator.",
        "summary": "Summary", "sum_start": "Starting point: {s}.", "sum_final": "Final check: {s}.", "sum_cost": "Total cost of the repairs: {c}.",
        "holds": "the grid holds in every tested case", "n_problems": "{n} elements outside a limit",
        "holds_new": "the requests add no new problem", "n_new": "{n} new problems with all requests together",
        "finalized": "This version is finalized.", "not_finalized": "This version is not finalized.",
        "s1": "1  Starting point", "s1_lead": "The original grid with zero requests and no repairs.",
        "s2": "2  The plan, in order", "s3": "3  Requests and decisions", "s4": "4  Final check", "s5": "5  Total cost",
        "s6": "6  Assumptions and evidence",
        "no_problem": "No problem in any tested case.", "more": "… and {n} more (all of them are in the Excel results).",
        "kind": "Problem", "element": "Element", "value": "Value", "limit": "Limit", "case": "Case", "status": "Status",
        "step": "Step {n}", "kinds": {"original": "Starting point", "repair": "Grid repair", "requests": "Requests added",
                                      "decision": "Decision", "plan": "Plan used", "final": "Final"},
        "titles_note": "Step titles are shown as they were saved.",
        "changed": "What it changed", "grid": "Grid", "cost": "Cost", "before": "Before", "after": "After", "verdict": "Verdict",
        "vmin": "Lowest voltage", "vmax": "Highest voltage", "max_line_loading": "Busiest cable", "transformer_loading": "Transformer",
        "fits": "holds", "fails": "outside a limit", "fits_new": "no new problem", "fails_new": "new problems",
        "nothing": "Nothing in the grid or the requests.",
        "added_repair": "Added: {m}", "removed_repair": "Removed: {m}", "added_requests": "{n} requests added: {ids}",
        "added_request": "1 request added: {ids}", "removed_requests": "Removed: {ids}", "final": "Project finalized",
        "replaced_later": "Replaced or removed later, not in the total: {m} ({c})",
        "id": "ID", "device": "Device", "home": "Home", "kw_req": "kW requested", "decision": "Decision", "kw_granted": "kW granted",
        "ev": "EV charger", "pv": "PV system", "no_requests": "This project has no requests.",
        "decisions": {"as_is": "Accepted as is", "limit_power": "Limited", "dim_14a": "§14a dimming", "reject": "Rejected",
                      None: "Not decided (checked as requested)"},
        "worst": "Worst values", "where": "Where", "cases": "Every case", "load": "{p} % load",
        "statuses": {"new": "new", "worse": "worse", "existing": "already there"},
        "problems": {"voltage_low": "Low voltage", "voltage_high": "High voltage", "line_loading": "Cable overloaded",
                     "transformer_loading": "Transformer overloaded", "calculation_failed": "Calculation failed"},
        "reason": "Reason", "measure": "Repair", "reasons": {"grid": "Grid problems (zero requests)", "requests": "For the requests"},
        "total": "Total", "unknown": "unknown", "no_repairs": "No repair.",
        "limits": "Limits", "lim": {"min_voltage_pu": "Lowest voltage", "max_voltage_pu": "Highest voltage",
                                    "max_line_loading_percent": "Cable loading", "max_transformer_loading_percent": "Transformer loading"},
        "case_list": "Cases", "samples": "Household-load samples", "hashes": "Study hashes",
        "h_start": "Starting point", "h_step": "Step {n}, after", "h_final": "Final check",
        "rule": "Pass and fail are decided on the unrounded values. A request check blames only what the requests change: "
                "a problem the grid already had counts against the requests only when it gets worse.",
        "measures": {"tap_up": "transformer tap {n} step up", "tap_down": "transformer tap {n} step down",
                     "cable": "second cable to {bus}", "trafo": "transformer {kva} kVA"},
        "homes": ("Home", "Cable", "Transformer", "Node"), "page": "Page {n}",
    },
    "de": {
        "title": "Bericht zum Netzprojekt", "project": "Projekt", "network": "Netz", "assumption": "Lastannahme",
        "version": "Version", "version_of": "{n} von {m}", "date": "Datum", "app": "App-Version",
        "assumptions": {"default": "Standard-Lastbereich: der Haushaltslastbereich der netzeigenen Untersuchung",
                        "stress": "Stresstest: Haushaltslast von 70 bis 100 %, vier Stufen"},
        "costs_note": "Kosten sind Planungsannahmen, keine offiziellen Preise.",
        "notice": "Vorläufige Untersuchung an einem öffentlichen Benchmark-Netz, kein reales Netz. Keine verbindliche Auskunft eines Netzbetreibers.",
        "summary": "Zusammenfassung", "sum_start": "Ausgangslage: {s}.", "sum_final": "Abschlussprüfung: {s}.",
        "sum_cost": "Gesamtkosten der Netzmaßnahmen: {c}.",
        "holds": "das Netz hält in jedem geprüften Fall", "n_problems": "{n} Elemente außerhalb einer Grenze",
        "holds_new": "die Anfragen verursachen kein neues Problem", "n_new": "{n} neue Probleme mit allen Anfragen zusammen",
        "finalized": "Diese Version ist abgeschlossen.", "not_finalized": "Diese Version ist nicht abgeschlossen.",
        "s1": "1  Ausgangslage", "s1_lead": "Das ursprüngliche Netz ohne Anfragen und ohne Netzmaßnahmen.",
        "s2": "2  Der Plan, Schritt für Schritt", "s3": "3  Anfragen und Entscheidungen", "s4": "4  Abschlussprüfung",
        "s5": "5  Gesamtkosten", "s6": "6  Annahmen und Nachweise",
        "no_problem": "In keinem geprüften Fall ein Problem.", "more": "… und {n} weitere (alle stehen in den Excel-Ergebnissen).",
        "kind": "Problem", "element": "Element", "value": "Wert", "limit": "Grenze", "case": "Fall", "status": "Stand",
        "step": "Schritt {n}", "kinds": {"original": "Ausgangslage", "repair": "Netzmaßnahme", "requests": "Anfragen hinzugefügt",
                                         "decision": "Entscheidung", "plan": "Lösungsplan", "final": "Abschluss"},
        "titles_note": "Die Titel der Schritte stehen so da, wie sie gespeichert wurden (meist englisch).",
        "changed": "Was sich geändert hat", "grid": "Netz", "cost": "Kosten", "before": "Vorher", "after": "Nachher", "verdict": "Ergebnis",
        "vmin": "Niedrigste Spannung", "vmax": "Höchste Spannung", "max_line_loading": "Höchste Kabelauslastung",
        "transformer_loading": "Transformator",
        "fits": "hält", "fails": "außerhalb einer Grenze", "fits_new": "kein neues Problem", "fails_new": "neue Probleme",
        "nothing": "Nichts am Netz oder an den Anfragen.",
        "added_repair": "Hinzugefügt: {m}", "removed_repair": "Entfernt: {m}", "added_requests": "{n} Anfragen hinzugefügt: {ids}",
        "added_request": "1 Anfrage hinzugefügt: {ids}", "removed_requests": "Entfernt: {ids}", "final": "Projekt abgeschlossen",
        "replaced_later": "Später ersetzt oder entfernt, nicht in der Summe: {m} ({c})",
        "id": "ID", "device": "Anlage", "home": "Haus", "kw_req": "kW beantragt", "decision": "Entscheidung", "kw_granted": "kW zugesagt",
        "ev": "Ladeeinrichtung", "pv": "PV-Anlage", "no_requests": "Dieses Projekt hat keine Anfragen.",
        "decisions": {"as_is": "Wie beantragt angenommen", "limit_power": "Begrenzt", "dim_14a": "Steuerung nach §14a",
                      "reject": "Abgelehnt", None: "Nicht entschieden (wie beantragt geprüft)"},
        "worst": "Ungünstigste Werte", "where": "Ort", "cases": "Alle Fälle", "load": "{p} % Last",
        "statuses": {"new": "neu", "worse": "schlechter", "existing": "schon vorhanden"},
        "problems": {"voltage_low": "Unterspannung", "voltage_high": "Überspannung", "line_loading": "Kabel überlastet",
                     "transformer_loading": "Transformator überlastet", "calculation_failed": "Berechnung fehlgeschlagen"},
        "reason": "Grund", "measure": "Netzmaßnahme",
        "reasons": {"grid": "Probleme des Netzes (ohne Anfragen)", "requests": "Für die Anfragen"},
        "total": "Summe", "unknown": "unbekannt", "no_repairs": "Keine Netzmaßnahme.",
        "limits": "Grenzen", "lim": {"min_voltage_pu": "Niedrigste Spannung", "max_voltage_pu": "Höchste Spannung",
                                     "max_line_loading_percent": "Kabelauslastung", "max_transformer_loading_percent": "Transformatorauslastung"},
        "case_list": "Fälle", "samples": "Stufen der Haushaltslast", "hashes": "Hashes der Untersuchungen",
        "h_start": "Ausgangslage", "h_step": "Schritt {n}, nachher", "h_final": "Abschlussprüfung",
        "rule": "Ob eine Grenze eingehalten ist, wird an den ungerundeten Werten entschieden. Eine Anfrage wird nur für das "
                "verantwortlich gemacht, was sie ändert: Ein Problem, das das Netz schon hatte, zählt nur, wenn es schlechter wird.",
        "measures": {"tap_up": "Transformatorstufe {n} hoch", "tap_down": "Transformatorstufe {n} herunter",
                     "cable": "zweites Kabel bis {bus}", "trafo": "Transformator {kva} kVA"},
        "homes": ("Haus", "Kabel", "Transformator", "Knoten"), "page": "Seite {n}",
    },
}


# ---------------------------------------------------------------------------------------------------
# Results

def _measures(state):
    return [r["measure"] for r in state["repairs"]]


def _outcome(state, memo):
    """What the grid of a state looks like: holds, worst values, problems, cases and the study hash."""
    key = repr((state["network_id"], state["assumption"], state["repairs"], state["requests"], sorted(state["decisions"].items())))
    if key in memo:
        return memo[key]
    net, assumption = state["network_id"], state["assumption"]
    if state["requests"]:
        requests = [{k: r[k] for k in ("id", "kind", "bus_id", "p_kw", "q_kvar") if k in r} for r in state["requests"]]
        # As is connects the request as requested, so it is left out of the check; the study is the same.
        decisions = {rid: d for rid, d in state["decisions"].items() if d["key"] != "as_is"}
        check = health.grid_check(net, assumption, _measures(state), requests, decisions)
        out = {"requests": True, "holds": check["holds_new"], "summary": check["summary"], "problems": check["problems"],
               "study_hash": check["study_hash"], "unresolved": check["unresolved"], "reason": check["reason"]}
    else:
        zero = health.zero_check(net, assumption, _measures(state))
        out = {"requests": False, "holds": zero["baseline"]["holds"], "summary": zero["baseline"],
               "problems": [{**p, "status": "existing"} for p in zero["problems"]], "study_hash": zero["study_hash"],
               "unresolved": zero["unresolved"], "reason": zero["reason"]}
    out["values"] = {k: (out["summary"][k] or {}).get("value") for k in VALUES}
    memo[key] = out
    return out


def _changes(before, after):
    """What a step changed from the state before it: repairs, requests and decisions added, removed or changed."""
    if before is None:
        return {"added_repairs": [], "removed_repairs": [], "added_requests": [], "removed_requests": [], "decisions": []}
    old_ids, new_ids = [r["id"] for r in before["requests"]], [r["id"] for r in after["requests"]]
    return {"added_repairs": [r for r in after["repairs"] if r not in before["repairs"]],
            "removed_repairs": [r for r in before["repairs"] if r not in after["repairs"]],
            "added_requests": [i for i in new_ids if i not in old_ids], "removed_requests": [i for i in old_ids if i not in new_ids],
            "decisions": [(i, d) for i, d in after["decisions"].items() if before["decisions"].get(i) != d]}


def _cost(repairs):
    costs = [r.get("cost_eur") for r in repairs]
    return None if any(c is None for c in costs) else round(sum(costs), 2)


def step_states(states, i):
    """(state before step i, state that made step i) of the last state in states (versions 0..n, in order).

    The step was made by the oldest version, going back without a gap, that has it unchanged; the state before is the
    version before that one (None for version 0). The original step is made by the original grid, with nothing before.
    """
    state = states[-1]
    step = state["steps"][i]
    if step["kind"] == "original":
        return None, {"network_id": state["network_id"], "assumption": state["assumption"], "repairs": [], "requests": [],
                      "decisions": {}}
    k = len(states) - 1
    while k > 0 and len(states[k - 1]["steps"]) > i and states[k - 1]["steps"][i] == step:
        k -= 1
    made = state if i == len(state["steps"]) - 1 else states[k]
    return (states[k - 1] if k > 0 else None), made


def results(file, n=None):
    """Everything the report and the workbook show for version n (default: the newest) of a project file."""
    versions = file["versions"]
    n = len(versions) - 1 if n is None else n
    if not 0 <= n < len(versions):
        raise IndexError(n)
    states = [v["state"] for v in versions[:n + 1]]
    state, memo = states[n], {}
    net, assumption = state["network_id"], state["assumption"]
    original = {"network_id": net, "assumption": assumption, "repairs": [], "requests": [], "decisions": {}}
    start = _outcome(original, memo)
    steps = []
    for i, step in enumerate(state["steps"]):
        before, made = step_states(states, i)
        changes = _changes(before, made)
        steps.append({**step, "changes": changes, "final": step["kind"] == "final",
                      "before": _outcome(before, memo) if before is not None else None, "after": _outcome(made, memo)})
    # A repair's cost is its saved cost_eur and the total is the sum over the repairs of this version. Each of them is
    # counted at the last step that added it; a repair a later step replaced (a larger transformer) or removed is shown
    # at its step as replaced, outside the total. So the step costs add up to the total.
    remaining = list(state["repairs"])
    for step in reversed(steps):
        counted, replaced = [], []
        for repair in step["changes"]["added_repairs"]:
            if repair in remaining:
                remaining.remove(repair)
                counted.append(repair)
            else:
                replaced.append(repair)
        step.update(cost_eur=_cost(counted), replaced_repairs=replaced)
    final = _outcome(state, memo)
    by_reason = {reason: _cost([r for r in state["repairs"] if r["reason"] == reason]) for reason in ("grid", "requests")}
    profile = study_profile(net)
    return {"project": file["project"], "app_version": file.get("app_version"), "version": n, "versions": len(versions),
            "created_at": versions[n]["created_at"], "state": state, "start": start, "steps": steps, "final": final,
            "costs": {**by_reason, "total": _cost(state["repairs"])},
            "limits": profile["limits"], "scenarios": [(s["id"], s.get("label", s["id"])) for s in profile["scenarios"]],
            "samples": sorted({c["load_multiplier"] for c in final["summary"]["cases"]})}


def summary_json(res):
    """The results in the shape the Finalize panel reads: no per-case map values."""
    def outcome(o):
        return None if o is None else {"requests": o["requests"], "holds": o["holds"], "values": o["values"],
                                       "problems": len(o["problems"]), "new": sum(p["status"] != "existing" for p in o["problems"]),
                                       "study_hash": o["study_hash"], "unresolved": o["unresolved"], "reason": o["reason"]}
    return {"version": res["version"], "finalized": res["state"]["finalized"], "costs": res["costs"], "start": outcome(res["start"]),
            "final": outcome(res["final"]),
            "steps": [{k: s[k] for k in ("n", "kind", "title", "cost_eur")} | {"replaced_cost_eur": _cost(s["replaced_repairs"]),
                      "before": outcome(s["before"]), "after": outcome(s["after"])} for s in res["steps"]]}


# ---------------------------------------------------------------------------------------------------
# Words

def _element(T, kind, element):
    home, cable, trafo, node = T["homes"]
    e = str(element)
    if kind == "transformer_loading" or e.startswith("transformer"):
        return trafo
    for prefix, word in (("home_", home), ("line_", cable), ("node_", node)):
        if e.startswith(prefix):
            return f"{word} {e[len(prefix):]}"
    return e


def _value(kind, v, lang):
    if v is None:
        return "—"
    return f"{_n(v, 4, lang)} p.u." if kind.startswith("voltage") or kind in ("vmin", "vmax") else f"{_n(v, 1, lang)} %"


def _eur(x, lang, T):
    if x is None:
        return T["unknown"]
    s = f"{x:,.0f}" if float(x).is_integer() else f"{x:,.2f}"
    if lang == "de":
        s = s.replace(",", "\u0001").replace(".", ",").replace("\u0001", ".")
    return f"{s} €"


def _measure(T, m):
    w = T["measures"]
    if m["kind"] == "tap_step":
        return w["tap_up" if m["steps"] < 0 else "tap_down"].format(n=abs(m["steps"]))
    if m["kind"] == "parallel_cable":
        return w["cable"].format(bus=_element(T, "", m["to_bus"]))
    if m["kind"] == "transformer_size":
        return w["trafo"].format(kva=f"{m['sn_kva']:g}")
    return m["kind"]


def _decision(T, d, lang):
    if d is None:
        return T["decisions"][None]
    word = T["decisions"][d["key"]]
    if d["key"] == "limit_power":
        return f"{word}: {_n(d['kw'], 1, lang)} kW"
    if d["key"] == "dim_14a":
        return f"{word}: {_n(DIM_KW, 1, lang)} kW"
    return word


def _granted(request, d):
    key = (d or {}).get("key", "as_is")
    return {"reject": 0.0, "limit_power": (d or {}).get("kw"), "dim_14a": min(DIM_KW, request["p_kw"])}.get(key, request["p_kw"])


def _change_lines(T, step, lang):
    c = step["changes"]
    lines = [T["added_repair"].format(m=_measure(T, r["measure"])) for r in c["added_repairs"]]
    lines += [T["removed_repair"].format(m=_measure(T, r["measure"])) for r in c["removed_repairs"]]
    lines += [T["replaced_later"].format(m=_measure(T, r["measure"]), c=_eur(r.get("cost_eur"), lang, T)) for r in step["replaced_repairs"]]
    if c["added_requests"]:
        ids = ", ".join(c["added_requests"])
        lines.append((T["added_request"] if len(c["added_requests"]) == 1 else T["added_requests"]).format(n=len(c["added_requests"]), ids=ids))
    if c["removed_requests"]:
        lines.append(T["removed_requests"].format(ids=", ".join(c["removed_requests"])))
    lines += [f"{rid}: {_decision(T, d, lang)}" for rid, d in c["decisions"]]
    if step["final"]:
        lines.append(T["final"])
    return lines or [T["nothing"]]


def _case_label(lang, cid, label):
    return CASES_DE.get(cid, label) if lang == "de" else label


def _verdict(T, o):
    if o["requests"]:
        return ("fits", T["fits_new"]) if o["holds"] else ("fail", T["fails_new"])
    return ("fits", T["fits"]) if o["holds"] else ("fail", T["fails"])


# ---------------------------------------------------------------------------------------------------
# PDF

def build_pdf(res, lang="en"):
    if lang not in TEXT:
        raise ValueError("lang must be en or de")
    from reportlab.lib.pagesizes import A4
    from reportlab.platypus import KeepTogether, PageBreak, SimpleDocTemplate, Spacer, Table, TableStyle

    T = TEXT[lang]
    margin = 40
    page_w, page_h = A4
    width = page_w - 2 * margin
    small, small_b, small_m = _style(7.8), _style(7.8, True), _style(7.8, colour=MUTED)
    body = _style(9, leading=12)
    cell = lambda t, s=small: _p(t, s)
    state, project = res["state"], res["project"]

    def heading(text):
        return _p(text, _style(12, True, ACCENT))

    def grid(rows, widths, head=True):
        t = Table(rows, colWidths=widths, repeatRows=1 if head else 0)
        style = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3),
                 ("TOPPADDING", (0, 0), (-1, -1), 1.8), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.8), ("LINEBELOW", (0, 0), (-1, -1), 0.4, RULE)]
        if head:
            style += [("BACKGROUND", (0, 0), (-1, 0), PANEL), ("LINEBELOW", (0, 0), (-1, 0), 0.7, MUTED)]
        t.setStyle(TableStyle(style))
        return t

    def problem_rows(problems, with_status):
        head = [T["kind"], T["element"], T["value"], T["limit"], T["case"]] + ([T["status"]] if with_status else [])
        rows = [[cell(h, small_b) for h in head]]
        for p in problems[:MAX_ROWS]:
            if p["kind"] == "calculation_failed":
                rows.append([cell(T["problems"]["calculation_failed"])] + [cell("—")] * (len(head) - 1))
                continue
            case = dict(res["scenarios"]).get(p["case"], p["case"])
            row = [cell(T["problems"].get(p["kind"], p["kind"])), cell(_element(T, p["kind"], p["element"])),
                   cell(_value(p["kind"], p["value"], lang), small_b), cell(_value(p["kind"], p["limit"], lang)),
                   cell(f"{_case_label(lang, p['case'], case)} · {T['load'].format(p=round(p['load_multiplier'] * 100))}")]
            if with_status:
                level = "existing" if p["status"] == "existing" else "fail"
                row.append(_Status("none" if level == "existing" else "fail", T["statuses"][p["status"]], 7.6))
            rows.append(row)
        w = [96, 70, 70, 62, 155] + ([70] if with_status else [])
        out = [grid(rows, [x * width / sum(w) for x in w])]
        if len(problems) > MAX_ROWS:
            out += [Spacer(1, 2), _p(T["more"].format(n=len(problems) - MAX_ROWS), small_m)]
        return out

    def values_table(pairs):
        """pairs: [(label, outcome)] -> one row per outcome with the four worst values and the verdict."""
        rows = [[cell("", small_b)] + [cell(T[k], small_b) for k in VALUES] + [cell(T["verdict"], small_b)]]
        for label, o in pairs:
            level, word = _verdict(T, o)
            rows.append([cell(label, small_b)] + [cell(_value(k, o["values"][k], lang)) for k in VALUES] + [_Status(level, word, 7.6)])
        w = [52, 80, 80, 80, 74, 120]
        return grid(rows, [x * width / sum(w) for x in w])

    # Cover
    net_name = NETWORKS.get(state["network_id"], (state["network_id"],) * 2)[lang == "de"]
    when = date.today().strftime("%d.%m.%Y" if lang == "de" else "%Y-%m-%d")
    story = [Spacer(1, 90), _p("GRIDFORM Connect", _style(11, True, ACCENT)), Spacer(1, 6), _p(T["title"], _style(26, True, leading=30)),
             Spacer(1, 10), _p(project["name"], _style(16, leading=20)), Spacer(1, 26)]
    meta = [(T["network"], f"{net_name} ({state['network_id']})"), (T["assumption"], T["assumptions"][state["assumption"]]),
            (T["version"], T["version_of"].format(n=res["version"], m=res["versions"] - 1)), (T["date"], when),
            (T["app"], str(res.get("app_version") or "—"))]
    mt = Table([[cell(k, _style(9, colour=MUTED)), cell(v, _style(9.5))] for k, v in meta], colWidths=[110, width - 110])
    mt.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                            ("LINEBELOW", (0, 0), (-1, -1), 0.4, RULE), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    start, final = res["start"], res["final"]
    s_text = T["holds"] if start["holds"] else T["n_problems"].format(n=len(start["problems"]))
    new = sum(p["status"] != "existing" for p in final["problems"])
    f_text = (T["holds_new"] if final["holds"] else T["n_new"].format(n=new)) if final["requests"] else \
        (T["holds"] if final["holds"] else T["n_problems"].format(n=len(final["problems"])))
    story += [mt, Spacer(1, 22), heading(T["summary"]), Spacer(1, 4),
              _p(T["sum_start"].format(s=s_text), body), _p(T["sum_final"].format(s=f_text), body),
              _p(T["sum_cost"].format(c=_eur(res["costs"]["total"], lang, T)), body),
              _p(T["finalized"] if state["finalized"] else T["not_finalized"], body), Spacer(1, 16),
              _p(T["costs_note"], _style(9.5, True)), PageBreak()]

    # 1 Starting point
    story += [heading(T["s1"]), Spacer(1, 3), _p(T["s1_lead"], body), Spacer(1, 4), values_table([(T["grid"], start)]), Spacer(1, 6)]
    story += problem_rows(start["problems"], False) if start["problems"] else [_p(T["no_problem"], body)]
    story += [Spacer(1, 14), heading(T["s2"]), Spacer(1, 2), _p(T["titles_note"], small_m), Spacer(1, 4)]

    # 2 The plan
    for step in res["steps"]:
        words = [T["step"].format(n=step["n"]), T["kinds"][step["kind"]]] + ([] if step["kind"] == "original" else [step["title"]])
        head = _p(" · ".join(words), _style(9.5, True))
        lines = [_p("• " + line, small) for line in _change_lines(T, step, lang)] if step["kind"] != "original" else []
        pairs = ([(T["before"], step["before"])] if step["before"] else []) + [(T["after"], step["after"])]
        cost = [] if step["kind"] == "original" else [_p(f"{T['cost']}: {_eur(step['cost_eur'], lang, T)}", small_b)]
        story.append(KeepTogether([head, Spacer(1, 2), *lines, Spacer(1, 3), values_table(pairs), Spacer(1, 2), *cost, Spacer(1, 9)]))

    # 3 Requests and decisions
    story += [Spacer(1, 4), heading(T["s3"]), Spacer(1, 4)]
    if state["requests"]:
        rows = [[cell(h, small_b) for h in (T["id"], T["device"], T["home"], T["kw_req"], T["decision"], T["kw_granted"])]]
        for r in state["requests"]:
            d = state["decisions"].get(r["id"])
            rows.append([cell(r["id"], small_b), cell(T.get(r["kind"], r["kind"])), cell(_element(T, "", r["bus_id"])),
                         cell(_n(r["p_kw"], 1, lang)), cell(_decision(T, d, lang)), cell(_n(_granted(r, d), 1, lang))])
        w = [70, 80, 60, 60, 160, 60]
        story.append(grid(rows, [x * width / sum(w) for x in w]))
    else:
        story.append(_p(T["no_requests"], body))

    # 4 Final check
    story += [Spacer(1, 14), heading(T["s4"]), Spacer(1, 3), _p(f_text[0].upper() + f_text[1:] + ".", _style(10, True, COLOUR["fits" if final["holds"] else "fail"])),
              Spacer(1, 4), values_table([(T["after"], final)]), Spacer(1, 6), _p(T["worst"], small_b), Spacer(1, 2)]
    worst = [[cell("", small_b), cell(T["value"], small_b), cell(T["where"], small_b), cell(T["case"], small_b)]]
    for k in VALUES:
        at = final["summary"][k]
        if at:
            case = dict(res["scenarios"]).get(at["case"], at["case"])
            worst.append([cell(T[k]), cell(_value(k, at["value"], lang), small_b), cell(_element(T, k, at["element"])),
                          cell(f"{_case_label(lang, at['case'], case)} · {T['load'].format(p=round(at['load_multiplier'] * 100))}")])
    story += [grid(worst, [width * 0.25, width * 0.2, width * 0.2, width * 0.35]), Spacer(1, 6)]
    if final["problems"]:
        story += problem_rows(final["problems"], True) + [Spacer(1, 6)]
    cases = final["summary"]["cases"]
    if cases:
        loads = res["samples"]
        rows = [[cell(T["cases"], small_b)] + [cell(T["load"].format(p=round(m * 100)), small_b) for m in loads]]
        for cid, label in res["scenarios"]:
            mine = {round(c["load_multiplier"], 6): c["holds"] for c in cases if c["case"] == cid}
            if not mine:
                continue
            rows.append([cell(_case_label(lang, cid, label))] +
                        [_Status("none" if mine.get(round(m, 6)) is None else "fits" if mine[round(m, 6)] else "fail",
                                 T["fits"] if mine.get(round(m, 6)) else T["fails"] if mine.get(round(m, 6)) is False else "—", 7.2)
                         for m in loads])
        story += [KeepTogether([grid(rows, [width * 0.3] + [width * 0.7 / len(loads)] * len(loads))])]

    # 5 Total cost
    story += [Spacer(1, 14), heading(T["s5"]), Spacer(1, 4)]
    if state["repairs"]:
        rows = [[cell(h, small_b) for h in (T["measure"], T["reason"], T["cost"])]]
        rows += [[cell(_measure(T, r["measure"])), cell(T["reasons"][r["reason"]]), cell(_eur(r.get("cost_eur"), lang, T))] for r in state["repairs"]]
        rows += [[cell(T["reasons"][k], small_b), cell(""), cell(_eur(res["costs"][k], lang, T), small_b)] for k in ("grid", "requests")]
        rows += [[cell(T["total"], _style(8.4, True)), cell(""), cell(_eur(res["costs"]["total"], lang, T), _style(8.4, True))]]
        story.append(grid(rows, [width * 0.45, width * 0.35, width * 0.2]))
    else:
        story.append(_p(T["no_repairs"], body))
    story += [Spacer(1, 3), _p(T["costs_note"], small_m)]

    # 6 Assumptions and evidence
    lim = res["limits"]
    lim_text = []
    for k, v in lim.items():
        unit = "p.u." if k.endswith("_pu") else "%"
        lim_text.append(f"{T['lim'].get(k, k)}: {_n(v, 2 if unit == 'p.u.' else 0, lang)} {unit}")
    story += [Spacer(1, 14), heading(T["s6"]), Spacer(1, 4), _p(T["limits"], small_b), _p(" · ".join(lim_text), small), Spacer(1, 4),
              _p(T["case_list"], small_b), _p(" · ".join(_case_label(lang, c, l) for c, l in res["scenarios"]), small), Spacer(1, 4),
              _p(T["samples"], small_b), _p(", ".join(f"{round(m * 100)} %" for m in res["samples"]) + f" — {T['assumptions'][state['assumption']]}", small),
              Spacer(1, 4), _p(T["rule"], small), Spacer(1, 6), _p(T["hashes"], small_b)]
    hashes = [(T["h_start"], start["study_hash"])] + [(T["h_step"].format(n=s["n"]), s["after"]["study_hash"]) for s in res["steps"] if s["kind"] != "original"]
    hashes.append((T["h_final"], final["study_hash"]))
    story.append(grid([[cell(k), cell(str(v), _style(7, colour=MUTED))] for k, v in hashes], [width * 0.25, width * 0.75], head=False))

    def page(canvas_, doc):
        canvas_.saveState()
        canvas_.setStrokeColor(RULE); canvas_.setLineWidth(0.6); canvas_.line(margin, margin + 16, margin + width, margin + 16)
        canvas_.setFont(_style(6.8).fontName, 6.8); canvas_.setFillColor(MUTED)
        canvas_.drawString(margin, margin + 5, _safe(T["notice"]))
        canvas_.drawString(margin, margin - 4, _safe(T["costs_note"]))
        canvas_.drawRightString(margin + width, margin + 5, _safe(T["page"].format(n=doc.page)))
        canvas_.restoreState()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=margin, rightMargin=margin, topMargin=margin, bottomMargin=margin + 26,
                            title=_safe(f"{T['title']}: {project['name']}"), author="GRIDFORM Connect", pageCompression=1)
    doc.build(story, onFirstPage=page, onLaterPages=page)
    return buf.getvalue()


# ---------------------------------------------------------------------------------------------------
# Excel

def _plain(value):
    """A cell value without the control characters an .xlsx file cannot hold (openpyxl raises on them)."""
    return ILLEGAL_CHARACTERS_RE.sub("", value) if isinstance(value, str) else value


def build_xlsx(res, lang="en"):
    lang = "de" if lang == "de" else "en"
    T = TEXT[lang]
    wb = Workbook()
    bold = Font(bold=True)
    labels = {
        "Plan": "Netzplanung", "Requests": "Anschlussanfragen", "Final check": "Abschlussprüfung", "Costs": "Kosten",
        "Step": "Schritt", "Kind": "Art", "Title": "Bezeichnung", "What it changed": "Änderung",
        "ID": "Kennung", "Home": "Anschlusspunkt", "kW requested": "Beantragt [kW]", "kW granted": "Zugesagt [kW]",
        "Decision key": "Entscheidungsschlüssel", "Decision": "Entscheidung", "Status": "Status",
        "Problem": "Problem", "Element": "Betriebsmittel", "Value": "Wert", "Value before": "Vorheriger Wert",
        "Limit": "Grenzwert", "Case": "Betriebsfall", "Load multiplier": "Lastfaktor", "Text": "Erläuterung",
        "Repair": "Netzmaßnahme", "Reason key": "Grundschlüssel", "Reason": "Grund", "Cost (EUR)": "Kosten [EUR]",
        "Verdict after": "Ergebnis nachher", "Study hash after": "Studienkennung nachher",
        "Total": "Gesamt", "For the requests": "Für Anschlussanfragen", "Grid problems (zero requests)": "Bestandsnetz ohne Anfragen",
    }
    def label(text):
        return labels.get(text, text) if lang == "de" else text

    def put(ws, row):
        ws.append([_plain(v) for v in row])

    def sheet(ws, head, rows, widths):
        put(ws, [label(value) for value in head])
        for c in ws[1]:
            c.font = bold
        for row in rows:
            put(ws, row)
        for i, w in enumerate(widths):
            ws.column_dimensions[get_column_letter(i + 1)].width = w
        ws.freeze_panes = "A2"

    ws = wb.active
    ws.title = label("Plan")
    head = ["Step", "Kind", "Title", "What it changed"]
    for k in VALUES:
        unit = "p.u." if k in ("vmin", "vmax") else "%"
        head += [f"{T[k]} {T['before']} [{unit}]", f"{T[k]} {T['after']} [{unit}]"]
    head += ["Verdict after", "Cost (EUR)", "Study hash after"]
    rows = []
    for s in res["steps"]:
        row = [s["n"], T["kinds"][s["kind"]], T["kinds"]["original"] if s["kind"] == "original" else s["title"],
               "; ".join(_change_lines(T, s, lang)) if s["kind"] != "original" else ""]
        for k in VALUES:
            row += [s["before"]["values"][k] if s["before"] else None, s["after"]["values"][k]]
        row += [_verdict(T, s["after"])[1], s["cost_eur"], s["after"]["study_hash"]]
        rows.append(row)
    sheet(ws, head, rows, [6, 16, 40, 50] + [14] * 8 + [16, 12, 66])

    rows = []
    for r in res["state"]["requests"]:
        d = res["state"]["decisions"].get(r["id"])
        rows.append([r["id"], r["kind"], r["bus_id"], r["p_kw"], (d or {}).get("key", "open"), _decision(T, d, lang), _granted(r, d)])
    sheet(wb.create_sheet(label("Requests")), ["ID", "Kind", "Home", "kW requested", "Decision key", "Decision", "kW granted"], rows,
          [14, 8, 12, 14, 14, 36, 12])

    final = res["final"]
    rows = [[p.get("status"), T["problems"].get(p["kind"], p["kind"]), p["element"], p["value"], p["baseline_value"] if "baseline_value" in p else None,
             p["limit"], p.get("case"), p.get("load_multiplier"), p.get("text")] for p in final["problems"]]
    ws = wb.create_sheet(label("Final check"))
    put(ws, [("Grenzen eingehalten" if final["holds"] else "Grenzen überschritten") if lang == "de" else ("Holds" if final["holds"] else "Does not hold"), ("Neue Probleme: " if lang == "de" else "New problems: ") + str(sum(p["status"] != "existing" for p in final["problems"])),
               "Study hash: " + final["study_hash"]])
    ws.append([])
    put(ws, [label(v) for v in ["Status", "Problem", "Element", "Value", "Value before", "Limit", "Case", "Load multiplier", "Text"]])
    for c in ws[3]:
        c.font = bold
    for row in rows:
        put(ws, row)
    for i, w in enumerate([12, 22, 16, 12, 12, 10, 20, 14, 70]):
        ws.column_dimensions[get_column_letter(i + 1)].width = w

    rows = [[_measure(T, r["measure"]), r["reason"], T["reasons"][r["reason"]], r.get("cost_eur")] for r in res["state"]["repairs"]]
    rows += [[], [label("Grid problems (zero requests)"), "grid", "", res["costs"]["grid"]], [label("For the requests"), "requests", "", res["costs"]["requests"]],
             [label("Total"), "", "", res["costs"]["total"]], [], [T["costs_note"]]]
    sheet(wb.create_sheet(label("Costs")), ["Repair", "Reason key", "Reason", "Cost (EUR)"], rows, [36, 12, 32, 14])
    overview = wb.create_sheet("Projektblatt" if lang == "de" else "Project record", 0)
    metadata = [[T["project"], res["project"]["name"]], [T["network"], res["state"]["network_id"]],
                [T["version"], res["version"]], [T["date"], res["created_at"]], [T["app"], res.get("app_version")],
                [T["assumption"], T["assumptions"][res["state"]["assumption"]]],
                [T["hashes"], res["final"]["study_hash"]], [T["samples"], ", ".join(str(v) for v in res["samples"])],
                [T["cost"], T["costs_note"]], [T["rule"], T["notice"]]]
    metadata += [[T["lim"].get(key, key) + (" [p.u.]" if "voltage" in key else " [%]"), value] for key, value in res["limits"].items()]
    metadata += [["Datenquelle", "https://simbench.de/en/download/datasets/" if res["state"]["network_id"].startswith("simbench_") else "Projekt-Netzimport bzw. dokumentiertes Referenznetz"],
                 ["Hinweis zu Grenzwerten", "Grenzwerte sind Studienannahmen. Betreiber-Planungsgrenzen und zeitliche Bewertung gesondert prüfen."]]
    metadata += [[T["case"], f"{key} · {name}"] for key, name in res["scenarios"]]
    sheet(overview, [T["project"], T["value"]], metadata, [42, 100])
    rules = wb.create_sheet("Regelwerksbezug" if lang == "de" else "Rules references")
    sheet(rules, ["Regelwerk", "Ausgabe / Stand", "Prüfumfang", "Prüfstatus", "Quelle"], [
        ["VDE-AR-N 4100", "2026-04", "Kundenanlagen am Niederspannungsnetz", "Anwendbarkeit und Umsetzung fachlich prüfen", "https://www.vde.com/de/fnn/themen/tar/tar-niederspannung/tar-niederspannung-vde-ar-n-4100"],
        ["VDE-AR-N 4105", "2026-03", "Erzeugungsanlagen am Niederspannungsnetz", "Anwendbarkeit und Umsetzung fachlich prüfen", "https://www.vde.com/de/fnn/themen/tar/tar-niederspannung/erzeugungsanlagen-am-niederspannungsnetz-vde-ar-n-4105-2018"],
        ["Westnetz TAB Niederspannung", "01.11.2026", "Betreiberanforderungen, nur bei Westnetz-Projekten anwendbar", "Keine vollständige TAB-Prüfung implementiert", "https://www.westnetz.de/content/dam/revu-global/westnetz/documents/bauen/ihr-weg-zum-netzanschluss/niederspannung/tab-niederspannung-ab-01112026.pdf"],
        ["§14a EnWG", "BNetzA Festlegungen", "Zeitweise netzorientierte Steuerung", "4,2-kW-Simulation ersetzt keine Prüfung von Gerät, EMS und Betriebsdauer", "https://www.bundesnetzagentur.de/DE/Vportal/Energie/SteuerbareVBE/start.html"],
        ["GRIDFORM", "Vorläufige Netzstudie", "AC-Leistungsfluss für gespeicherte Annahmen", "Keine Konformitätsbescheinigung; Betreiberkriterien gesondert prüfen", ""],
    ], [30, 20, 54, 75, 100])
    revisions = wb.create_sheet("Änderungsverlauf" if lang == "de" else "Revision history")
    sheet(revisions, ["Version", "Zeitpunkt UTC", "Änderung"] if lang == "de" else ["Version", "Timestamp UTC", "Change"],
          [[v['n'], v['created_at'], v['note']] for v in res.get('revision_history', [])], [14, 30, 100])
    research = wb.create_sheet("Kapazitätsstudien" if lang == "de" else "Research studies")
    rows = []
    for record in res.get('research_runs', []):
        data, inp = record['result'], record['input']
        context = data.get('context', data)
        common = [record['id'], record['created_at'], inp['study_type'], inp['version'], inp['step']]
        if inp['study_type'] == 'capacity':
            rows.append(common + [data['bus_id'], data['kind'], None, data.get('capacity_kw'), data.get('status'),
                                  data.get('candidate', data['baseline']).get('study_hash'), data.get('scope')])
        elif inp['study_type'] == 'research':
            for trial in data['trials']:
                rows.append(common + [', '.join(data['homes']), data['kind'], trial['power_per_home_kw'],
                                      trial['total_additional_kw'], 'unresolved' if trial['unresolved'] else 'passes' if trial['holds'] else 'fails',
                                      trial.get('study_hash'), data.get('scope')])
        else:
            rows.append(common + [context['request_id'], context['basis'], context['requested_kw'], context['simulated_kw'],
                                  data['status'], context.get('inputs_hash'), '; '.join(context.get('approximations', []))])
    head = (["Studienkennung", "Zeitpunkt UTC", "Studientyp", "Version", "Schritt", "Anschlusspunkte / Anfrage", "Art / Basis", "Prüfleistung [kW]", "Ergebnisleistung [kW]", "Ergebnis", "Eingabe-/Studienhash", "Geltungsbereich"]
            if lang == "de" else ["Study ID", "Timestamp UTC", "Study type", "Version", "Step", "Homes / request", "Kind / basis", "Test power [kW]", "Result power [kW]", "Result", "Input/study hash", "Scope"])
    sheet(research, head, rows, [38, 28, 16, 10, 10, 30, 18, 20, 20, 16, 38, 80])
    for worksheet in wb.worksheets:
        header = 3 if worksheet.title == label("Final check") else 1
        worksheet.freeze_panes = f"A{header + 1}"
        worksheet.auto_filter.ref = f"A{header}:{get_column_letter(worksheet.max_column)}{worksheet.max_row}"
        worksheet.sheet_view.showGridLines = False
        worksheet.print_title_rows = f"1:{header}"
        worksheet.print_options.horizontalCentered = True
        worksheet.sheet_properties.pageSetUpPr.fitToPage = True
        worksheet.page_setup.orientation = "landscape"
        worksheet.page_setup.paperSize = worksheet.PAPERSIZE_A4
        worksheet.page_setup.fitToWidth = 1
        worksheet.page_setup.fitToHeight = 0
        worksheet.print_area = worksheet.dimensions
        worksheet.oddFooter.center.text = f"GRIDFORM · v{res['version']} · &P / &N"
        for cell in worksheet[header]:
            cell.font = Font(name="Calibri", bold=True, color="FFFFFF", size=11)
            cell.fill = PatternFill("solid", fgColor="173C45")
            cell.alignment = Alignment(wrap_text=True, vertical="center")
        worksheet.row_dimensions[header].height = 42
        for row in worksheet.iter_rows(min_row=header + 1):
            for cell in row:
                cell.alignment = Alignment(vertical="top", wrap_text=True)
                if isinstance(cell.value, (int, float)):
                    cell.number_format = "0.0000" if worksheet.title == label("Plan") and 5 <= cell.column <= 8 else "#,##0.00"
                if cell.row % 2 == 0:
                    cell.fill = PatternFill("solid", fgColor="F0F5F6")
    # Saved titles and ids are text: one that starts with "=" must not become a formula (=HYPERLINK(...)) in Excel.
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                if c.data_type == "f":
                    c.data_type = "s"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
