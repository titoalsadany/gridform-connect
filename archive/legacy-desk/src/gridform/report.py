"""Excel report of a checked request list: summary, voltages, cable loading and assumptions.

The input is a batch result made by this server. The report re-derives the worst case and the
closest limit from those numbers with the same normalised-margin rule the engine uses.
"""
import io
from datetime import date

from openpyxl import Workbook
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .network import topology

VERDICT = {"within_limits_all_samples": "Fits", "mixed_across_samples": "Check: depends on household load",
           "violation_all_samples": "Does not fit", "indeterminate": "Calculation failed"}
HEAD = PatternFill("solid", fgColor="E8EEEC")
RED = PatternFill("solid", fgColor="FBD5D0")


def _binding(case, limits, topo):
    """(normalised margin, element, value, limit, margin in percentage points) closest to its limit."""
    best = None
    def consider(norm, element, value, limit, margin):
        nonlocal best
        if best is None or norm < best[0]:
            best = (norm, element, value, limit, margin)
    for i, v in enumerate(case["V"]):
        name = topo["buses"][i]["id"]
        lo, hi = limits["min_voltage_pu"], limits["max_voltage_pu"]
        consider((v - lo) / lo, name, v, lo, (v - lo) * 100)
        consider((hi - v) / hi, name, v, hi, (hi - v) * 100)
    for i, x in enumerate(case["L"]):
        lim = limits["max_line_loading_percent"]
        consider((lim - x) / lim, topo["lines"][i]["id"], x, lim, lim - x)
    lim = limits["max_transformer_loading_percent"]
    consider((lim - case["T"]) / lim, "transformer", case["T"], lim, lim - case["T"])
    return best


def _case_name(key):
    scen, load = key.split("_")
    return f"{'High load' if scen == 'last' else 'High solar'} at {round(float(load) * 100)} % household load"


def _process(r):
    if r["kind"] == "pv":
        return "Connection request (VDE-AR-N 4105)"
    return "Approval needed (above 12 kVA, NAV §19(2))" if r["p"] > 12 else "Registration only (NAV §19(2))"


def _header(ws, row, widths):
    ws.append(row)
    for i, w in enumerate(widths, start=1):
        c = ws.cell(row=ws.max_row, column=i)
        c.font, c.fill = Font(bold=True), HEAD
        c.alignment = Alignment(wrap_text=True, vertical="top")
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = f"B{ws.max_row + 1}"   # a string: touching the cell would add an empty row


def build_xlsx(batch):
    network_id = batch["meta"]["network"]
    topo, limits = topology(network_id), batch["limits"]
    order = [k for k in batch["order"] if batch["variants"][k].get("cases")]
    queue = batch.get("mode") in ("queue", "auto")
    auto = batch.get("mode") == "auto"
    wb = Workbook()

    ws = wb.active; ws.title = "Summary"
    cols = ["Request", "Type", "Connection point", "Feeder", "Distance (m)", "Power (kW)", "Process", "Verdict",
            "Worst case", "Closest limit at", "Value", "Limit", "Margin (pp)", "Study"]
    widths = [12, 13, 16, 8, 12, 11, 30, 26, 32, 18, 9, 8, 12, 11]
    if queue:
        cols[1:1] = ["Position", "Approved"]; widths[1:1] = [9, 10]
    if auto:
        cols.insert(3, "Requested (kW)"); widths.insert(3, 12)
    _header(ws, cols, widths)
    worst = {}
    buses = {b["id"]: b for b in topo["buses"]}
    for rid in batch["order"]:
        r = batch["variants"][rid]
        b = buses.get(r["bus"], {})
        row = [rid, "EV charger" if r["kind"] == "ev" else "Solar", r["bus"], b.get("feeder"), b.get("dist_m"), r["p"],
               _process(r), VERDICT.get(r["rob"], r["rob"])]
        if r.get("cases"):
            key = min(r["cases"], key=lambda k: _binding(r["cases"][k], limits, topo)[0])
            worst[rid] = key
            _, element, value, limit, margin = _binding(r["cases"][key], limits, topo)
            row += [_case_name(key), element, round(value, 4), limit, round(margin, 2), r["hash"]]
        else:
            row += ["", "", "", "", "", r.get("hash", "")]
        if queue:
            row[1:1] = [r.get("position"), "yes" if r.get("approved") else "no"]
        if auto:
            row.insert(3, (r.get("resolution") or {}).get("requested_kw", r["p"]))
        ws.append(row)
    margin_col = get_column_letter(len(cols) - 1)
    ws.conditional_formatting.add(f"{margin_col}2:{margin_col}{ws.max_row}", CellIsRule(operator="lessThan", formula=["0"], fill=RED))

    for title, field, unit, lim in (("Voltages (worst case)", "V", "p.u.", None), ("Cable loading (worst case)", "L", "%", limits["max_line_loading_percent"])):
        sh = wb.create_sheet(title)
        items = topo["buses"] if field == "V" else topo["lines"]
        _header(sh, ["Element", "Feeder", "Distance (m)" if field == "V" else "Length (m)"] + [f"{rid} ({unit})" for rid in order],
                [16, 8, 12] + [13] * len(order))
        for i, item in enumerate(items):
            sh.append([item["id"], item.get("feeder"), item.get("dist_m", item.get("length_m"))] +
                      [round(batch["variants"][rid]["cases"][worst[rid]][field][i], 4 if field == "V" else 1) for rid in order])
        if order:
            area = f"D2:{get_column_letter(3 + len(order))}{sh.max_row}"
            if field == "V":
                sh.conditional_formatting.add(area, CellIsRule(operator="notBetween", formula=[str(limits["min_voltage_pu"]), str(limits["max_voltage_pu"])], fill=RED))
            else:
                sh.conditional_formatting.add(area, CellIsRule(operator="greaterThan", formula=[str(lim)], fill=RED))

    sh = wb.create_sheet("Assumptions")
    sh.column_dimensions["A"].width, sh.column_dimensions["B"].width = 26, 100
    rows = [("Report date", date.today().isoformat()), ("Network", topo["name"]), ("Source", topo["source"]),
            ("Licence", topo["license"]), ("Model hash", topo["model_hash"]),
            ("Check mode", "Auto-resolve: queue; for a request that does not fit the tool first tries one transformer tap step, then the largest power that fits with a reserve; every choice is checked again" if auto else "Queue: approved requests are added to the grid for later ones" if queue else "Each request checked alone on today's grid"),
            *([("Measures taken by auto-resolve", "; ".join(f"transformer tap {m['steps']:+d} step" for m in batch.get("adopted_measures", []) if m["kind"] == "tap_step") or "none")] if auto else []),
            ("Voltage limits", f"{limits['min_voltage_pu']}–{limits['max_voltage_pu']} p.u."),
            ("Loading limits", f"cables {limits['max_line_loading_percent']} %, transformer {limits['max_transformer_loading_percent']} %"),
            ("Limits note", topo["profile"]["limits_note"])]
    rows += [(f"Case: {s['id']}", s["description"]) for s in topo["profile"]["scenarios"]]
    rows += [("Household load samples", ", ".join(f"{round(float(k.split('_')[1]) * 100)} %" for k in sorted(batch["base"]) if k.startswith("last"))),
             ("Solver", f"pandapower {batch['meta'].get('pandapower')}, Newton-Raphson, balanced three-phase power flow"),
             ("Engine", f"GRIDFORM Connect {batch['meta'].get('engine')}"),
             ("Not covered", "Phase imbalance, protection, short circuit, harmonics; time series."),
             ("Status", "Educational model, not a grid operator's assessment. Engineering review required; no connection approval.")]
    for k, v in rows:
        sh.append([k, v]); sh.cell(row=sh.max_row, column=1).font = Font(bold=True)
        sh.cell(row=sh.max_row, column=2).alignment = Alignment(wrap_text=True, vertical="top")

    out = io.BytesIO(); wb.save(out)
    return out.getvalue()
