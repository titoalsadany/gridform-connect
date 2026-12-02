"""Growth scenarios: what happens to a grid as a share of its homes gets an EV charger.

Every run is one load flow on the operating case that limits EV charging first (as in
hosting.py), with chargers added at randomly chosen homes. Three strategies are compared:
no action, §14a dimming, and a greedy reinforcement priced from planning assumptions.
"""
import math
import statistics
from collections import Counter
from copy import deepcopy

import numpy as np
import pandapower as pp

from . import engine
from .fixes import DIM_KW
from .hosting import _binding_case
from .models import ConnectionRequest, Measure, StudyLimits
from .network import connection_buses, path_lines, study_profile, tree
from .reinforce import COST_LABEL, NOT_OFFICIAL, STANDARD_KVA, checked_costs

LEVELS = (0.1, 0.2, 0.3, 0.4, 0.5)
CHARGER_KW = 11.0
G_INFINITY = 0.25          # simultaneity factor the curve tends to for many chargers
MAX_ROUNDS = 8             # greedy reinforcement stops after this many measures
STRATEGIES = ("none", "dimming", "reinforce")
NOTE = "Screening on a benchmark network. Engineering review required."
LIMIT_WORDS = {"voltage_low": "low voltage", "voltage_high": "high voltage",
               "line_loading": "cable loading", "transformer_loading": "transformer loading"}


def simultaneity(chargers):
    """Planning assumption: g(n) = 0.25 + 0.75 * n^(-3/4); 1.0 for one charger, about 0.29 for 50."""
    return G_INFINITY + (1 - G_INFINITY) * chargers ** -0.75 if chargers else 0.0


def _count(level, homes):
    return max(1, math.floor(level * homes + 0.5))


def _draw(homes, chargers, seed):
    """The first `chargers` homes of a fixed random order, so a seed's draws are nested across levels."""
    order = np.random.default_rng(seed).permutation(len(homes))
    return [homes[i] for i in order[:chargers]]


def _with_chargers(case, buses, kw_each):
    """A copy of the case with one charger load of kw_each at every named bus."""
    net = deepcopy(case)
    if buses:
        index = dict(zip(net.bus.name, net.bus.index))
        pp.create_loads(net, [int(index[b]) for b in buses], p_mw=kw_each / 1000, q_mvar=0.0,
                        name=[f"growth_ev_{b}" for b in buses])
    return net


def _metrics(result):
    if result["status"] != "ok":
        return {"holds": False, "worst_voltage_pu": None, "max_line_loading_percent": None,
                "transformer_loading_percent": None, "first_limit": "calculation_failed"}
    return {"holds": result["within_limits"],
            "worst_voltage_pu": min(b["vm_pu"] for b in result["buses"]),
            "max_line_loading_percent": max(l["loading_percent"] for l in result["lines"]),
            "transformer_loading_percent": max(t["loading_percent"] for t in result["transformers"]),
            "first_limit": result["controlling_constraint"]["kind"]}


# --- greedy reinforcement -------------------------------------------------------------

MEASURE_LIMIT = "measure limit reached"


def _larger_transformer(net, costs):
    """(measure, None), or (None, why no larger transformer can be priced)."""
    current = float(net.trafo.sn_mva.iloc[0]) * 1000
    larger = next((k for k in STANDARD_KVA if k > current + 1e-6), None)
    if larger is None:
        return None, "no larger standard transformer size"
    if costs[f"transformer_{larger}_kva_eur"] is None:
        return None, f"no transformer price set for {larger} kVA"
    return Measure(kind="transformer_size", sn_kva=larger), None


def _fed_bus(net):
    """Name of the bus each line feeds, seen from the LV busbar."""
    _, info = tree(net)
    return {info[b]["line"]: str(net.bus.at[b, "name"]) for b in info if info[b]["line"] is not None}


def _cable_section(net, result):
    """A parallel cable from the first overloaded line to the worst one on its route."""
    fed = _fed_bus(net)
    worst = result["controlling_constraint"]["element"]
    line = int(net.line.index[net.line.name == worst][0])
    route = path_lines(net, fed[line])
    overloaded = {v["element"] for v in result["violations"] if v["kind"] == "line_loading"}
    on_route = [i for i, l in enumerate(route) if str(net.line.at[l, "name"]) in overloaded and net.line.at[l, "parallel"] < 2]
    if not on_route:
        return None
    first = on_route[0]
    try:
        return Measure(kind="parallel_cable", to_bus=fed[line], from_bus=fed[route[first - 1]] if first else None)
    except ValueError:              # a cable end this tool cannot name
        return None


def _cable_to_low_bus(net, result):
    """A parallel cable from the station to the lowest-voltage bus whose route is not yet doubled."""
    low = sorted((v for v in result["violations"] if v["kind"] == "voltage_low"), key=lambda v: v["value"])
    for violation in low:
        route = path_lines(net, violation["element"])
        if route and (net.line.parallel.loc[route] < 2).any():
            try:
                return Measure(kind="parallel_cable", to_bus=violation["element"])
            except ValueError:
                continue
    return None


def _tap_up(net, measures):
    trafo = net.trafo.iloc[0]
    if any(m.kind == "tap_step" for m in measures) or "tap_pos" not in net.trafo or trafo.tap_pos != trafo.tap_pos:
        return None
    if int(trafo.tap_pos) - 1 < int(trafo.tap_min):
        return None
    return Measure(kind="tap_step", steps=-1)       # one step down on the HV side raises the LV voltage


def _next_measure(net, result, measures, costs):
    """(measure, None) for the measure that addresses the controlling constraint, or (None, why no rule applies)."""
    kind = result["controlling_constraint"]["kind"]
    if kind == "transformer_loading":
        return _larger_transformer(net, costs)
    if kind == "line_loading":
        measure = _cable_section(net, result)
        return measure, None if measure else "no overloaded cable section left to double"
    if kind == "voltage_low":
        measure = _tap_up(net, measures) or _cable_to_low_bus(net, result)
        return measure, None if measure else "no tap step and no low-voltage route left to double"
    return None, f"no rule for {LIMIT_WORDS.get(kind, kind)}"


def _cost(base, net, measures, costs):
    """Cable metres newly doubled, one tap visit, and one transformer swap to the final size."""
    doubled = (net.line.parallel >= 2) & (base.line.parallel < 2)
    metres = float(net.line.length_km[doubled].sum()) * 1000
    eur = metres * costs["cable_eur_per_m"]
    if any(m.kind == "tap_step" for m in measures):
        eur += costs["tap_site_visit_eur"]
    final_kva = float(net.trafo.sn_mva.iloc[0]) * 1000
    if final_kva > float(base.trafo.sn_mva.iloc[0]) * 1000 + 1e-6:
        price = costs.get(f"transformer_{int(round(final_kva))}_kva_eur")
        if price is None:
            raise ValueError(f"Set a planning cost for a {final_kva:g} kVA transformer to price this plan")
        eur += price
    return round(eur, 2)


def greedy(stressed, limits, costs, max_rounds=MAX_ROUNDS):
    """Add measures while limits are broken; a feasible plan, not a proven cheapest one.

    stop_reason says why an unsolved run stopped: the measure limit, or the rule that found no measure.
    """
    net, measures, reason = deepcopy(stressed), [], None
    result = engine.solve_case(net, limits)
    while result["within_limits"] is False:
        if len(measures) >= max_rounds:
            reason = MEASURE_LIMIT
            break
        measure, reason = _next_measure(net, result, measures, costs)
        if measure is None:
            break
        engine.apply_measures(net, [measure])
        measures.append(measure)
        result = engine.solve_case(net, limits)
    if result["within_limits"] is None:
        reason = "calculation failed"
    return {"solved": result["within_limits"] is True, "rounds": len(measures),
            "stop_reason": None if result["within_limits"] is True else reason,
            "measures": [m.model_dump(mode="json") for m in measures],
            "cost_eur": _cost(stressed, net, measures, costs), "metrics": _metrics(result)}


# --- summaries -------------------------------------------------------------------------

def _spread(values):
    values = [v for v in values if v is not None]
    if not values:
        return None
    return {"min": round(min(values), 4), "median": round(statistics.median(values), 4), "max": round(max(values), 4)}


def _summary(metrics):
    # The limit that breaks first, counted over the draws that break; over all draws (the closest limit) if none does.
    broken = [m for m in metrics if m["holds"] is not True] or metrics
    return {"holds_share": round(sum(m["holds"] is True for m in metrics) / len(metrics), 4),
            "worst_voltage_pu": _spread(m["worst_voltage_pu"] for m in metrics),
            "max_line_loading_percent": _spread(m["max_line_loading_percent"] for m in metrics),
            "transformer_loading_percent": _spread(m["transformer_loading_percent"] for m in metrics),
            "first_limit": Counter(m["first_limit"] for m in broken).most_common(1)[0][0]}


def _reinforce_summary(runs):
    return {**_summary([r["metrics"] for r in runs]),
            "cost_eur": _spread(r["cost_eur"] for r in runs if r["solved"]),
            "all_solved": all(r["solved"] for r in runs),
            "seeds": [{"seed": seed, **{k: r[k] for k in ("solved", "rounds", "stop_reason", "cost_eur", "measures")}}
                      for seed, r in enumerate(runs)]}


def _level(case, limits, costs, homes, level, seeds, charger_kw):
    chargers = _count(level, len(homes))
    factor = simultaneity(chargers)
    runs = {name: [] for name in STRATEGIES}
    for seed in range(seeds):
        buses = _draw(homes, chargers, seed)
        stressed = _with_chargers(case, buses, charger_kw * factor)
        runs["none"].append(_metrics(engine.solve_case(stressed, limits)))
        runs["dimming"].append(_metrics(engine.solve_case(_with_chargers(case, buses, min(DIM_KW, charger_kw * factor)), limits)))
        runs["reinforce"].append(greedy(stressed, limits, costs))
    return {"level": level, "share_percent": round(level * 100, 1), "chargers": chargers,
            "simultaneity_factor": round(factor, 4), "kw_per_charger": round(charger_kw * factor, 3),
            "strategies": {"none": _summary(runs["none"]), "dimming": _summary(runs["dimming"]),
                           "reinforce": _reinforce_summary(runs["reinforce"])}}


def _fails(strategy, row):
    result = row["strategies"][strategy]
    return not result["all_solved"] if strategy == "reinforce" else result["holds_share"] < 1


def _first_failing(rows):
    return {s: next((r["level"] for r in rows if _fails(s, r)), None) for s in STRATEGIES}


def _pct(level):
    return f"{level * 100:g} %"


def _euros(cost):
    if cost["min"] == cost["max"]:
        return f"{cost['min']:,.0f} €"
    return f"{cost['min']:,.0f} € to {cost['max']:,.0f} € (median {cost['median']:,.0f} €)"


def _conclusions(rows, failing):
    out = []
    for strategy, words in (("none", "Without action"), ("dimming", f"With §14a dimming of every charger to {DIM_KW:g} kW")):
        level = failing[strategy]
        if level is None:
            out.append(f"{words} the limits hold in every draw up to {_pct(rows[-1]['level'])} adoption.")
            continue
        row = next(r for r in rows if r["level"] == level)
        first = row["strategies"][strategy]["first_limit"]
        out.append(f"{words} the limits first break at {_pct(level)} adoption ({row['chargers']} chargers); "
                   f"the most common first limit there is {LIMIT_WORDS.get(first, first)}.")
    if failing["reinforce"] is not None:
        row = next(r for r in rows if r["level"] == failing["reinforce"])
        seeds = row["strategies"]["reinforce"]["seeds"]
        why = Counter(s["stop_reason"] or "not solved" for s in seeds if not s["solved"])
        words = "; ".join(f"{(f'{r} ({MAX_ROUNDS} measures)' if r == MEASURE_LIMIT else r)} in {n} of {len(seeds)} draws"
                          for r, n in why.most_common())
        out.append(f"The greedy reinforcement did not keep every draw within limits at {_pct(failing['reinforce'])} "
                   f"adoption: {words}.")
    if failing["none"] is None:
        top = rows[-1]["strategies"]["none"]
        out.append(f"At {_pct(rows[-1]['level'])} adoption without action the closest limit is "
                   f"{LIMIT_WORDS.get(top['first_limit'], top['first_limit'])}: lowest voltage "
                   f"{top['worst_voltage_pu']['min']:.3f} p.u., transformer loading up to "
                   f"{top['transformer_loading_percent']['max']:.0f} %, cable loading up to "
                   f"{top['max_line_loading_percent']['max']:.0f} %.")
    else:
        solved = [r for r in rows if r["strategies"]["reinforce"]["all_solved"] and r["level"] >= failing["none"]]
        for row in [solved[0], solved[-1]] if len(solved) > 1 else solved:
            out.append(f"At {_pct(row['level'])} adoption the greedy reinforcement kept every draw within limits "
                       f"for {_euros(row['strategies']['reinforce']['cost_eur'])} at the planning prices.")
    return out[:4]


def _assumptions(network_id, profile, costs, charger_kw):
    scenario, sweep = profile["scenarios"][0], profile["sweep"]
    table = ", ".join(f"{n}: {simultaneity(n):.2f}" for n in (1, 2, 5, 10, 20, 50, 100))
    return [
        f"Operating case: '{scenario['id']}' with household demand x{scenario['load_scale'] * sweep['load_scale_max']:g}"
        f"{', source at ' + format(scenario['source_vm_pu'], 'g') + ' p.u.' if 'source_vm_pu' in scenario else ''}; "
        "the one case that limits EV charging first. Other cases and the demand sweep are not checked.",
        f"Each selected home gets one {charger_kw:g} kW charger at power factor 1. Homes are drawn uniformly at random "
        "with numpy default_rng(seed); for one seed the homes of a lower level are part of every higher level.",
        f"Simultaneity factor g(n) = {G_INFINITY:g} + {1 - G_INFINITY:g} * n^(-3/4) for n chargers, so each charger "
        f"draws g(n) x {charger_kw:g} kW. Values: {table} (planning assumption, not a standard value).",
        f"Dimming (§14a EnWG): every charger is held to at most {DIM_KW:g} kW, so each draws the smaller of {DIM_KW:g} kW "
        f"and g(n) x {charger_kw:g} kW. Once g(n) x {charger_kw:g} kW is below {DIM_KW:g} kW, dimming changes nothing in this "
        "screening: a simultaneity factor averages the chargers and cannot show the short coincident peaks that dimming "
        "is meant for. Use the year simulation to judge dimming.",
        f"Reinforcement is greedy, at most {MAX_ROUNDS} measures: a larger standard transformer for transformer loading, "
        "a second cable on the overloaded section for cable loading, one tap step and then a second cable to the "
        "lowest-voltage bus for low voltage. It is a feasible plan, not a proven cheapest.",
        "Reinforcement cost counts the metres of cable newly doubled, one tap site visit and one transformer swap to "
        "the final size.",
        *[f"{COST_LABEL[k]}: {'not set' if v is None else f'{v:g} €'} ({NOT_OFFICIAL})." for k, v in costs.items()],
        "Heat pumps are not modelled; only EV chargers are added. Existing PV is off in this case.",
        "Balanced three-phase steady-state load flow; phase imbalance of single-phase charging is not modelled.",
        f"Limits: {profile['limits']}.",
    ]


def scenarios(network_id, levels=LEVELS, seeds=5, charger_kw=CHARGER_KW, costs=None):
    """Adoption levels x random draws x strategies on the binding EV case."""
    costs = checked_costs(costs)
    profile = study_profile(network_id)
    limits = StudyLimits(**profile["limits"])
    case, _ = _binding_case(network_id, "ev", profile)
    homes = connection_buses(network_id)
    rows = [_level(case, limits, costs, homes, level, seeds, charger_kw) for level in sorted(set(levels))]
    failing = _first_failing(rows)
    return {"network_id": network_id, "homes": len(homes), "seeds": seeds, "charger_kw": charger_kw,
            "levels": rows, "first_failing_level": failing,
            "chargers_per_level": {str(r["level"]): r["chargers"] for r in rows},
            "conclusions": _conclusions(rows, failing), "costs": costs,
            "assumptions": _assumptions(network_id, profile, costs, charger_kw), "note": NOTE}


def _planned(base, network_id, requests, measures, scenario):
    """A copy of the binding EV case with the plan's measures and its requests at delivered power."""
    case = deepcopy(base)
    engine.apply_measures(case, measures)
    homes = set(connection_buses(network_id))
    for number, request in enumerate(requests, start=1):
        if request.bus_id not in homes:
            raise ValueError("Connection bus is not supported by the selected network")
        engine._add_device(case, request, scenario, f"plan_{number}")
    return case


def future_proof(network_id, requests=(), measures=(), level=0.3, seeds=5, costs=None):
    """Does a plan still hold when a share of the remaining homes adds a charger?"""
    costs = checked_costs(costs)
    requests = [ConnectionRequest.model_validate(r) for r in requests]
    measures = [Measure.model_validate(m) for m in measures]
    profile = study_profile(network_id)
    limits = StudyLimits(**profile["limits"])
    base, _ = _binding_case(network_id, "ev", profile)
    case = _planned(base, network_id, requests, measures, profile["scenarios"][0])
    taken = {r.bus_id for r in requests}
    homes = [h for h in connection_buses(network_id) if h not in taken]
    chargers = _count(level, len(homes))
    kw = CHARGER_KW * simultaneity(chargers)
    metrics = [_metrics(engine.solve_case(_with_chargers(case, _draw(homes, chargers, seed), kw), limits))
               for seed in range(seeds)]
    summary = _summary(metrics)
    general = _assumptions(network_id, profile, costs, CHARGER_KW)
    held = sum(m["holds"] is True for m in metrics)
    verdict = (f"With this plan the grid stays within limits in {held} of {seeds} random draws at {_pct(level)} adoption."
               if held == seeds else
               f"With this plan the limits break in {seeds - held} of {seeds} random draws at {_pct(level)} adoption; "
               f"the most common first limit is {LIMIT_WORDS.get(summary['first_limit'], summary['first_limit'])}.")
    return {"network_id": network_id, "level": level, "chargers": chargers, "seeds": seeds,
            "simultaneity_factor": round(simultaneity(chargers), 4), **summary,
            "plan_cost_eur": _cost(base, case, measures, costs), "verdict": verdict,
            "assumptions": [*general[:3], "The plan's requests run at their delivered power, without a simultaneity "
                            "factor; the growth chargers are drawn from the remaining homes.", *general[5:]],
            "note": NOTE}
