"""Reinforcement options for a connection request, compared by planning cost.

Every option is its own engine run on the network as it stands, and an option that
does not hold is still returned, marked as such. The costs are planning assumptions.
"""
import math

from . import engine
from .batch import house_number
from .fixes import DIM_KW, HOLDS, _largest_power
from .models import MAX_MEASURES, ConnectionRequest, Measure, StudyInput, StudyLimits, UncertaintySweep
from .network import build_network, path_lines, study_profile, tree

STANDARD_KVA = (250, 400, 630, 800, 1000)
COSTS = {"cable_eur_per_m": 120, "tap_site_visit_eur": 300, "transformer_250_kva_eur": None,
         "transformer_400_kva_eur": 14000, "transformer_630_kva_eur": 18000,
         "transformer_800_kva_eur": 22000, "transformer_1000_kva_eur": 26000}
COST_LIMITS = {"cable_eur_per_m": 10_000}
COST_LABEL = {"cable_eur_per_m": "Cable including civil works, per metre",
              "tap_site_visit_eur": "Site visit to change the transformer tap",
              **{f"transformer_{k}_kva_eur": f"Transformer swap to {k} kVA" for k in STANDARD_KVA}}
NOT_OFFICIAL = "planning assumption, edit to your operator's values — not an official price"


def checked_costs(overrides=None):
    """COSTS with valid overrides applied. Raises ValueError for an unknown key or a bad value."""
    costs = dict(COSTS)
    for key, value in (overrides or {}).items():
        if key not in COSTS:
            raise ValueError(f"Unknown cost item: {key}")
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) \
                or not 0 <= value <= COST_LIMITS.get(key, 10_000_000):
            raise ValueError(f"Cost {key} must be a non-negative number within the allowed range")
        costs[key] = value
    return costs


def _assumptions(costs):
    figures = [f"{COST_LABEL[k]}: {'not set' if v is None else f'{v:g} €'} ({NOT_OFFICIAL})." for k, v in costs.items()]
    return figures + [
        "A larger transformer is modelled by raising only its rating; vk and vkr percent, no-load losses and the tap changer stay as they are.",
        "A second cable is modelled as a copy of the existing cable laid in parallel on the same route.",
        "Dimming under §14a EnWG is checked only in the dimmed state, at 4.2 kW.",
        "Who pays and the lead time are simple planning labels. Your operator's connection terms decide them.",
        "Costs cover only the items listed. Losses, outages, permits and cost sharing are not included.",
    ]


def _binding(result):
    if result["status"] != "ok":
        return None
    c = min((case["proposed"]["controlling_constraint"] for case in result["cases"]), key=lambda c: c["normalized_margin"])
    return {"kind": c["kind"], "element": c["element"], "value": round(c["value"], 4), "limit": c["limit"],
            "unit": c["unit"], "margin": round(c["margin"], 4)}


def options(network_id, request, existing=(), applied=(), limits=None, costs=None, sweep=None, progress=None):
    """Calculated reinforcement options for a request that leaves the limits, cheapest holding first.
    sweep: the load samples (a project's load assumption); None takes the network's default range.
    progress: called with no arguments after each engine run."""
    request = ConnectionRequest.model_validate(request)
    existing = tuple(ConnectionRequest.model_validate(r) for r in existing)
    applied = tuple(Measure.model_validate(m) for m in applied)
    costs = checked_costs(costs)
    profile = study_profile(network_id)
    limits = limits or StudyLimits(**profile["limits"])
    sweep = sweep or UncertaintySweep(**profile["sweep"])

    def assess(req, measures=()):
        result = engine.assess(StudyInput(network_id=network_id, request=req, existing=existing,
                                          measures=applied + tuple(measures), limits=limits, uncertainty=sweep))
        if progress is not None:
            progress()
        return result

    def at(kw):
        return request.model_copy(update={"p_kw": kw, "q_kvar": request.q_kvar * kw / max(request.p_kw, 1e-9)})

    original = assess(request)
    out = {"network_id": network_id, "request": request.model_dump(mode="json"),
           "original": {"robustness": original["summary"]["robustness"], "binding": _binding(original),
                        "study_hash": original["provenance"]["study_hash"]},
           "options": [], "skipped": [], "cheapest_holding": None, "cheapest_full_power": None,
           "costs": costs, "assumptions": _assumptions(costs),
           "note": "Each option is its own calculation. Engineering review required; no connection approval."}
    if original["summary"]["robustness"] == HOLDS:
        return {**out, "request_fits_already": True, "reason": "The request already fits in every tested case. No reinforcement is needed."}
    if original["status"] != "ok":
        return {**out, "request_fits_already": False, "reason": "The calculation failed, so no options were compared."}

    def add(key, title, what, req, measures, breakdown, who_pays, lead_time):
        # A measure identical to one already applied is not offered: engine.apply_measures would model it as one
        # more cable on the same route, while a project's repairs (project_solve.apply_plan) keep each measure once.
        if any(m in applied for m in measures):
            skip(key, "This grid measure is already applied on this grid.")
            return None
        if len(applied) + len(measures) > MAX_MEASURES:
            skip(key, f"The grid already holds {MAX_MEASURES} grid measures, the most one study takes.")
            return None
        result = assess(req, measures)
        rows = [{"item": item, "quantity": q, "unit": unit, "unit_cost_eur": price, "eur": round(q * price, 2)}
                for item, q, unit, price in breakdown]
        holds = result["summary"]["robustness"] == HOLDS
        out["options"].append({
            "key": key, "title": title, "what": what,
            "measures": [m.model_dump(mode="json") for m in applied + tuple(measures)],
            "holds": holds, "robustness": result["summary"]["robustness"], "binding": _binding(result),
            "study_hash": result["provenance"]["study_hash"], "cost_eur": round(sum(r["eur"] for r in rows), 2),
            "cost_breakdown": rows, "who_pays": who_pays, "lead_time": lead_time,
            "grants_full_power": holds and req.p_kw >= request.p_kw, "delivered_kw": req.p_kw})
        return out["options"][-1]

    def skip(key, reason):
        out["skipped"].append({"key": key, "reason": reason})

    net = build_network(network_id)
    trafo = net.trafo.iloc[0]
    visit = ("Site visit to change the tap", 1, "visit", costs["tap_site_visit_eur"])
    tap = None
    has_tap = "tap_pos" in net.trafo and trafo.tap_pos == trafo.tap_pos
    if not has_tap:
        skip("tap_step", "This transformer has no tap changer in the model.")
    elif any(m.kind == "tap_step" for m in applied):
        skip("tap_step", "A tap step is already applied on this grid.")
    else:
        voltages = [b["vm_pu"] for c in original["cases"] for b in c["proposed"]["buses"]]
        low, high = min(voltages) < limits.min_voltage_pu, max(voltages) > limits.max_voltage_pu
        step = -1 if low and not high else 1 if high and not low else -1 if request.kind == "ev" else 1
        if int(trafo.tap_min) <= int(trafo.tap_pos) + step <= int(trafo.tap_max):
            tap = Measure(kind="tap_step", steps=step)
            tap_run = add("tap_step", f"Move the transformer tap one step ({'raise' if step < 0 else 'lower'} the voltage by about {float(trafo.tap_step_percent):g} %)",
                          "The station transformer shifts every voltage in the grid up or down by one step.",
                          request, [tap], [visit], "grid operator", "weeks")
        else:
            skip("tap_step", "The tap is already at the end of its range.")

    limited = _largest_power(request, limits, network_id, existing, applied, sweep, progress)
    if limited:
        add("limit_power", f"Limit the device to {limited['p']:g} kW",
            "The device runs at the largest power, in 0.1 kW steps, that fits in every tested case.",
            at(limited["p"]), [], [], "customer", "immediate")
    else:
        skip("limit_power", "No power above zero fits on this grid.")

    if request.kind == "ev" and request.p_kw > DIM_KW:
        add("dim_14a", f"Allow the operator to dim the charger to {DIM_KW:g} kW (§14a EnWG)",
            "The operator may lower the charger to 4.2 kW while the grid is stressed; this checks that dimmed state.",
            request.model_copy(update={"p_kw": DIM_KW, "q_kvar": 0}), [], [], "customer", "weeks")

    lines = path_lines(net, request.bus_id)
    metres = round(float(net.line.length_km.loc[lines].sum()) * 1000, 1)
    add("parallel_cable", f"Lay a second cable from the station to House {house_number(request.bus_id)}",
        "A second cable along the whole route halves the resistance, so less voltage is lost and each cable carries half the current.",
        request, [Measure(kind="parallel_cable", to_bus=request.bus_id)],
        [("Second cable including civil works", metres, "m", costs["cable_eur_per_m"])], "grid operator", "months")

    overloaded = {v["element"] for c in original["cases"] for v in c["proposed"]["violations"] if v["kind"] == "line_loading"}
    on_path = [i for i, line in enumerate(lines) if str(net.line.at[line, "name"]) in overloaded]
    if not overloaded:
        skip("parallel_cable_section", "The limit is not a cable loading, so a partial cable would not address it.")
    elif not on_path:
        skip("parallel_cable_section", "The overloaded cable is not on the route to this connection.")
    elif on_path[0] == 0 and on_path[-1] == len(lines) - 1:
        skip("parallel_cable_section", "The overloaded section is the whole route, which is the full second cable above.")
    else:
        _, info = tree(net)
        fed = {info[b]["line"]: str(net.bus.at[b, "name"]) for b in info if info[b]["line"] is not None}
        first, last = on_path[0], on_path[-1]
        section = lines[first:last + 1]
        length = round(float(net.line.length_km.loc[section].sum()) * 1000, 1)
        try:
            measure = Measure(kind="parallel_cable", to_bus=fed[lines[last]],
                              from_bus=fed[lines[first - 1]] if first else None)
        except ValueError:
            skip("parallel_cable_section", "The section ends at a bus this tool cannot name as a cable end.")
        else:
            names = ", ".join(str(net.line.at[line, "name"]) for line in section)
            add("parallel_cable_section", f"Lay a second cable on the overloaded section only ({length:g} m)",
                f"A second cable is laid only where the cable is overloaded ({names}).",
                request, [measure], [("Second cable including civil works", length, "m", costs["cable_eur_per_m"])],
                "grid operator", "months")

    sizes = [m.sn_kva for m in applied if m.kind == "transformer_size"]
    current = sizes[-1] if sizes else float(trafo.sn_mva) * 1000
    larger = next((k for k in STANDARD_KVA if k > current + 1e-6), None)
    if larger is None:
        skip("transformer_size", "There is no larger standard transformer size in this comparison.")
    elif not engine.catalogue_covers(net, larger):
        skip("transformer_size", "No catalogue unit for this voltage ratio.")
    elif costs[f"transformer_{larger}_kva_eur"] is None:
        skip("transformer_size", f"Set a planning cost for a {larger} kVA transformer to compare this option.")
    else:
        add("transformer_size", f"Replace the transformer with a {larger} kVA unit",
            f"A larger transformer, {current:g} kVA to {larger} kVA, carries more power and loses a little less voltage.",
            request, [Measure(kind="transformer_size", sn_kva=larger)],
            [(f"Transformer swap to {larger} kVA", 1, "unit", costs[f"transformer_{larger}_kva_eur"])], "grid operator", "months")

    if tap is not None and tap_run is not None and not tap_run["holds"]:
        both = _largest_power(request, limits, network_id, existing, applied + (tap,), sweep, progress)
        if both and both["p"] > (limited["p"] if limited else 0):
            add("tap_and_limit", f"Move the tap one step and limit the device to {both['p']:g} kW",
                "The tap step and a power limit together let the device run at more power than the limit alone.",
                at(both["p"]), [tap], [visit], "grid operator", "weeks")
        else:
            skip("tap_and_limit", "A tap step does not let the device run at more power than the limit alone.")

    out["options"].sort(key=lambda o: (not o["holds"], o["cost_eur"], -o["delivered_kw"]))
    holding = [o for o in out["options"] if o["holds"]]
    out["cheapest_holding"] = holding[0]["key"] if holding else None
    out["cheapest_full_power"] = next((o["key"] for o in holding if o["grants_full_power"]), None)
    return {**out, "request_fits_already": False,
            "reason": None if holding else "No calculated option fits in every tested case."}
