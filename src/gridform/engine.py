"""Deterministic, balanced steady-state assessments with finite sampled uncertainty."""
from collections import OrderedDict
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import platform
from threading import Lock
import numpy as np
import pandapower as pp
from pandapower.powerflow import LoadflowNotConverged
from . import __version__
from .models import StudyInput, StudyLimits
from .network import build_network, NETWORK_SPEC, connection_buses, model_fingerprint, network_detail, path_lines, study_profile

SOLVER_SETTINGS = dict(algorithm="nr", calculate_voltage_angles=True, init="flat",
                       max_iteration=30, tolerance_mva=1e-10,
                       trafo_model="t", trafo_loading="current", numba=False)
SCENARIOS = [
    {"id": "high_demand", "load_scale": 1.0, "pv_scale": 0.0,
     "description": "100% model household demand before uncertainty; no PV; EV at full rating."},
    {"id": "high_generation", "load_scale": 0.2, "pv_scale": 1.0,
     "description": "20% household demand before uncertainty; existing and requested PV at full rating; EV at full rating."},
]
LIMITATIONS = [
    "Selected allowlisted example network; not a German operator model.",
    "Balanced three-phase steady-state PQ model; no neutral, phase imbalance, harmonics, protection or short-circuit study.",
    "Limits are user-selected study thresholds, not VDE/TAB compliance or a connection approval.",
    "Finite load-scaling samples are sensitivity cases, not probabilities or proof over the continuous interval.",
    "Scenario assumptions are illustrative and are not verified worst-case operating conditions.",
    "Cable current rating is an assumed input, not an installation-specific ampacity calculation.",
]


def _hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def preflight(net):
    """Validate supported topology/parameters; never accept silently unsupplied buses."""
    if net.bus.empty or len(net.ext_grid) != 1 or not net.ext_grid.in_service.all():
        raise ValueError("Exactly one active external grid and at least one bus are required")
    for kind in ("switch", "impedance", "gen", "storage", "trafo3w", "shunt", "dcline"):
        if not net[kind].empty:
            raise ValueError(f"Unsupported element table: {kind}")
    for kind in ("bus", "line", "trafo", "load", "sgen"):
        table = net[kind]
        if not table.in_service.all():
            raise ValueError(f"Out-of-service elements are unsupported: {kind}")
    fields = {"bus": ["vn_kv"], "line": ["length_km", "r_ohm_per_km", "x_ohm_per_km", "c_nf_per_km", "max_i_ka"],
              "trafo": ["sn_mva", "vn_hv_kv", "vn_lv_kv", "vk_percent", "vkr_percent", "pfe_kw", "i0_percent"],
              "load": ["p_mw", "q_mvar"], "sgen": ["p_mw", "q_mvar"], "ext_grid": ["vm_pu"]}
    for table, columns in fields.items():
        if not np.isfinite(net[table][columns].to_numpy(dtype=float)).all():
            raise ValueError(f"Missing/non-finite parameters in {table}")
    for table, columns in {"bus": ["vn_kv"], "line": ["length_km", "max_i_ka"],
                           "trafo": ["sn_mva", "vn_hv_kv", "vn_lv_kv", "vk_percent"], "ext_grid": ["vm_pu"]}.items():
        if (net[table][columns] <= 0).any().any():
            raise ValueError(f"Nonpositive parameter in {table}")
    if (net.line[["r_ohm_per_km", "x_ohm_per_km", "c_nf_per_km"]] < 0).any().any():
        raise ValueError("Negative line parameters unsupported")
    if ((net.line.r_ohm_per_km + net.line.x_ohm_per_km) <= 0).any():
        raise ValueError("Zero impedance line")
    if (net.trafo.vkr_percent > net.trafo.vk_percent).any() or (net.trafo[["vkr_percent", "pfe_kw", "i0_percent"]] < 0).any().any():
        raise ValueError("Invalid transformer parameters")
    buses = set(net.bus.index)
    adjacency = {b: set() for b in buses}
    for table, a, b in ((net.line, "from_bus", "to_bus"), (net.trafo, "hv_bus", "lv_bus")):
        for x, y in zip(table[a].tolist(), table[b].tolist()):
            if x not in buses or y not in buses:
                raise ValueError("Equipment references unknown bus")
            adjacency[x].add(y); adjacency[y].add(x)
    for kind in ("load", "sgen", "ext_grid"):
        if not set(net[kind].bus).issubset(buses):
            raise ValueError(f"Unknown bus in {kind}")
    seen, pending = set(), [net.ext_grid.bus.iloc[0]]
    while pending:
        bus = pending.pop()
        if bus not in seen:
            seen.add(bus); pending.extend(adjacency[bus] - seen)
    if seen != buses:
        raise ValueError("Disconnected/unsupplied buses")


def solver_settings(net):
    settings = dict(SOLVER_SETTINGS)
    # Nonzero transformer phase shifts need angle-aware initialization; a
    # purely resistive circuit must avoid the DC initializer (division by X=0).
    if not net.trafo.empty and (net.trafo.shift_degree.abs() > 1e-12).any():
        settings["init"] = "dc"
    return settings


def solve_case(net, limits=None, copy=True):
    """Solve a copy (or, with copy=False, the throwaway net itself). Return explicit error state rather than partial success."""
    limits = limits or StudyLimits()
    case = deepcopy(net) if copy else net
    try:
        preflight(case)
        pp.runpp(case, **solver_settings(case))
        if not case.converged:
            raise ValueError("Solver did not converge")
        for table, cols in ((case.res_bus, ["vm_pu", "p_mw", "q_mvar"]),
                            (case.res_line, ["loading_percent", "pl_mw"]),
                            (case.res_trafo, ["loading_percent", "pl_mw"])):
            if not np.isfinite(table[cols].to_numpy(dtype=float)).all():
                raise ValueError("Non-finite solver results")
    except (ValueError, FloatingPointError, LoadflowNotConverged) as exc:
        return {"status": "error", "within_limits": None, "error": str(exc)}
    names = lambda table, res: case[table].loc[res.index, "name"].tolist()
    rb, rl, rt = case.res_bus, case.res_line, case.res_trafo
    buses = [{"id": str(n), "vm_pu": float(v)} for n, v in zip(names("bus", rb), rb.vm_pu.tolist())]
    lines = [{"id": str(n), "loading_percent": float(lp), "current_a": float(i*1000), "loss_kw": float(pl*1000)}
             for n, lp, i, pl in zip(names("line", rl), rl.loading_percent.tolist(), rl.i_ka.tolist(), rl.pl_mw.tolist())]
    transformers = [{"id": str(n), "loading_percent": float(lp), "loss_kw": float(pl*1000)}
                    for n, lp, pl in zip(names("trafo", rt), rt.loading_percent.tolist(), rt.pl_mw.tolist())]
    constraints = []
    for bus in buses:
        for kind, limit, margin in (("voltage_low", limits.min_voltage_pu, bus["vm_pu"]-limits.min_voltage_pu),
                                   ("voltage_high", limits.max_voltage_pu, limits.max_voltage_pu-bus["vm_pu"])):
            constraints.append({"element": bus["id"], "kind": kind, "value": bus["vm_pu"], "limit": limit,
                                "unit": "pu", "margin": margin, "normalized_margin": margin/limit})
    for collection, kind, limit in ((lines, "line_loading", limits.max_line_loading_percent),
                                    (transformers, "transformer_loading", limits.max_transformer_loading_percent)):
        for item in collection:
            margin = limit - item["loading_percent"]
            constraints.append({"element": item["id"], "kind": kind, "value": item["loading_percent"],
                                "limit": limit, "unit": "%", "margin": margin, "normalized_margin": margin/limit})
    violations = [c for c in constraints if c["margin"] < 0]
    loss_kw = float((case.res_line.pl_mw.sum()+case.res_trafo.pl_mw.sum())*1000)
    source_kw = float(case.res_ext_grid.p_mw.sum()*1000)
    load_kw = float(case.res_load.p_mw.sum()*1000)
    generation_kw = float(case.res_sgen.p_mw.sum()*1000)
    return {"status": "ok", "within_limits": not violations, "buses": buses, "lines": lines,
            "transformers": transformers, "violations": violations,
            "controlling_constraint": min(constraints, key=lambda c: c["normalized_margin"]),
            "power_balance": {"source_kw": source_kw, "load_kw": load_kw, "generation_kw": generation_kw,
                              "loss_kw": loss_kw, "residual_kw": source_kw+generation_kw-load_kw-loss_kw}}


def apply_measures(net, measures):
    """Change the network itself. Raises ValueError for a measure the network cannot take."""
    for measure in measures:
        if measure.kind == "tap_step":
            trafo = net.trafo.iloc[0]
            if "tap_pos" not in net.trafo or trafo.tap_pos != trafo.tap_pos:
                raise ValueError("This transformer has no tap changer in the model")
            position = int(trafo.tap_pos) + measure.steps
            if not int(trafo.tap_min) <= position <= int(trafo.tap_max):
                raise ValueError("Tap position outside the transformer's range")
            net.trafo["tap_pos"] = position
        elif measure.kind == "transformer_size":
            _replace_transformer(net, measure.sn_kva)
        else:
            if not {measure.to_bus, measure.from_bus or measure.to_bus} <= set(net.bus.name):
                raise ValueError("parallel_cable target is not in the selected network")
            lines = path_lines(net, measure.to_bus)
            if measure.from_bus:
                start = path_lines(net, measure.from_bus)
                if lines[:len(start)] != start:
                    raise ValueError("parallel_cable from_bus is not on the way to to_bus")
                lines = lines[len(start):]
            net.line.loc[lines, "parallel"] += 1


_EQUIPMENT_FILE = (Path(__file__).parent / "data" / "equipment.json").read_bytes()
EQUIPMENT = json.loads(_EQUIPMENT_FILE)
# Identifies the catalogue a study's transformer_size measures install; part of the study hash.
EQUIPMENT_DIGEST = hashlib.sha256(_EQUIPMENT_FILE).hexdigest()


def catalogue_transformer(sn_kva, vn_hv_kv, vn_lv_kv):
    """The catalogue unit of this size and voltage ratio (data/equipment.json). ValueError if there is none."""
    for unit in EQUIPMENT["transformers"]:
        if (abs(unit["sn_kva"] - sn_kva) < 1e-6 and abs(unit["vn_hv_kv"] - vn_hv_kv) < 1e-6
                and abs(unit["vn_lv_kv"] - vn_lv_kv) < 1e-6):
            return unit
    raise ValueError(f"No catalogue transformer for {sn_kva:g} kVA {vn_hv_kv:g}/{vn_lv_kv:g} kV")


def catalogue_covers(net, sn_kva):
    """Whether the catalogue has a unit of this size for the voltage ratio of every transformer in net.

    The ratio must match exactly: a grid at, say, 21/0.4 kV is not given the 20/0.4 kV unit.
    """
    try:
        for _, trafo in net.trafo.iterrows():
            catalogue_transformer(sn_kva, float(trafo.vn_hv_kv), float(trafo.vn_lv_kv))
    except ValueError:
        return False
    return True


def _tap_position(old, tap):
    """The new unit's tap position giving the same voltage change as the old unit's position.

    The position counts from the tap changer's neutral, so the offset from the old neutral is carried, not the number.
    A tap changer on the other side moves the ratio the other way: a step up on the HV winding lowers the LV voltage,
    a step up on the LV winding raises it, so the offset changes sign. With a different step size the offset becomes
    the closest number of new steps. The result is clamped to the new unit's range, which then cannot give the whole
    change. Without old tap data the new unit starts at its neutral position.
    """
    def value(field):
        try:
            v = float(old.get(field))
        except (TypeError, ValueError):
            return None
        return v if v == v else None
    position, neutral = value("tap_pos"), value("tap_neutral")
    if position is None or neutral is None:
        return tap["neutral"]
    offset = position - neutral
    side = old.get("tap_side")
    if side in ("hv", "lv") and side != tap["side"]:
        offset = -offset
    step = value("tap_step_percent")
    if step is not None and step > 0 and abs(step - tap["step_percent"]) > 1e-9:
        offset = offset * step / tap["step_percent"]
    # Clamped: a position the new range lacks is replaced by its nearest end (less change than the old unit gave).
    return min(max(tap["neutral"] + int(round(offset)), tap["min"]), tap["max"])


def _replace_transformer(net, sn_kva):
    """Install the catalogue unit: its own rating, impedance, losses, magnetising current and tap changer.

    Kept from the old unit: the buses, the voltage ratio it is chosen by, the phase shift (the vector group is a grid
    specification the replacement is ordered with) and the tap setting's effect on the voltage (_tap_position).
    """
    for index, old in net.trafo.iterrows():
        unit = catalogue_transformer(sn_kva, float(old.vn_hv_kv), float(old.vn_lv_kv))
        tap = unit["tap"]
        position = _tap_position(old, tap)
        net.trafo.loc[index, ["sn_mva", "vk_percent", "vkr_percent", "pfe_kw", "i0_percent"]] = [
            unit["sn_kva"] / 1000, unit["vk_percent"], unit["vkr_percent"], unit["pfe_kw"], unit["i0_percent"]]
        net.trafo.loc[index, ["tap_side", "tap_changer_type"]] = [tap["side"], "Ratio"]
        net.trafo.loc[index, ["tap_neutral", "tap_min", "tap_max", "tap_step_percent", "tap_step_degree", "tap_pos"]] = [
            tap["neutral"], tap["min"], tap["max"], tap["step_percent"], 0.0, position]
        net.trafo.loc[index, "std_type"] = None


def _add_device(net, request, scenario, name):
    """PV follows the scenario's solar level; an EV charger always runs at its full rating."""
    bus = int(net.bus.index[net.bus.name == request.bus_id][0])
    power_scale = scenario["pv_scale"] if request.kind == "pv" else 1
    creator = pp.create_sgen if request.kind == "pv" else pp.create_load
    creator(net, bus, p_mw=request.p_kw/1000*power_scale, q_mvar=request.q_kvar/1000*power_scale, name=name)


_BASELINES: "OrderedDict[tuple, dict]" = OrderedDict()
_BASELINES_LOCK = Lock()
BASELINE_CACHE_SIZE = 512


def _cached_baseline(key):
    """A copy of the solved grid without the request, or None. Cached by everything that result depends on."""
    with _BASELINES_LOCK:
        hit = _BASELINES.get(key)
        if hit is None:
            return None
        _BASELINES.move_to_end(key)
        return deepcopy(hit)


def _solve_baseline(net, key, limits):
    result = solve_case(net, limits, copy=False)
    if result.get("status") != "ok":
        return result  # a failed baseline is not kept, so the next study tries again
    with _BASELINES_LOCK:
        _BASELINES[key] = deepcopy(result)
        while len(_BASELINES) > BASELINE_CACHE_SIZE:
            _BASELINES.popitem(last=False)
    return result


def assess(study: StudyInput):
    """Run baseline/proposed pairs for every declared scenario and uncertainty sample."""
    if not isinstance(study, StudyInput):
        study = StudyInput.model_validate(study)
    base = build_network(study.network_id)
    allowed = set(connection_buses(study.network_id))
    if study.request.bus_id not in allowed or any(d.bus_id not in allowed for d in study.existing):
        raise ValueError("Connection bus is not supported by the selected network")
    apply_measures(base, study.measures)
    scenarios = study_profile(study.network_id)["scenarios"]
    multipliers = sorted(set(float(x) for x in np.linspace(study.uncertainty.load_scale_min,
        study.uncertainty.load_scale_max, study.uncertainty.samples)))
    cases, solved = [], {}
    # The grid before the request does not depend on the request: solved once per grid state and reused.
    fingerprint = model_fingerprint(base)
    existing_key = json.dumps([d.model_dump(mode="json") for d in study.existing], sort_keys=True)
    limits_key = json.dumps(study.limits.model_dump(mode="json"), sort_keys=True)
    for scenario in scenarios:
        for multiplier in multipliers:
            # SimBench's n1 case has the same factors as hL: identical inputs are solved once.
            factors = (scenario["load_scale"], scenario.get("q_load_scale"), scenario["pv_scale"], scenario.get("source_vm_pu"), multiplier)
            if factors in solved:
                cases.append({**deepcopy(solved[factors]), "scenario": scenario["id"]})
                continue
            baseline = deepcopy(base)
            baseline.load["p_mw"] *= scenario["load_scale"] * multiplier
            baseline.load["q_mvar"] *= scenario.get("q_load_scale", scenario["load_scale"]) * multiplier
            if "source_vm_pu" in scenario:
                baseline.ext_grid["vm_pu"] = scenario["source_vm_pu"]
            baseline.sgen[["p_mw", "q_mvar"]] *= scenario["pv_scale"]
            for number, device in enumerate(study.existing, start=1):
                _add_device(baseline, device, scenario, f"approved_{number}")
            key = (fingerprint, existing_key, factors, limits_key)
            before = _cached_baseline(key)
            if before is None:
                proposed = deepcopy(baseline)
                before = _solve_baseline(baseline, key, study.limits)
            else:
                proposed = baseline     # not solved, so the request can go straight into it
            _add_device(proposed, study.request, scenario, "connection_request")
            after = solve_case(proposed, study.limits, copy=False)
            delta = None
            if before["status"] == after["status"] == "ok":
                delta = {"bus_voltage_pu": {a["id"]: a["vm_pu"]-b["vm_pu"] for b,a in zip(before["buses"],after["buses"])},
                         "line_loading_percentage_points": {a["id"]: a["loading_percent"]-b["loading_percent"] for b,a in zip(before["lines"],after["lines"])},
                         "transformer_loading_percentage_points": {a["id"]: a["loading_percent"]-b["loading_percent"] for b,a in zip(before["transformers"],after["transformers"])}}
            cases.append({"scenario": scenario["id"], "load_multiplier": multiplier, "baseline": before, "proposed": after, "delta": delta})
            solved[factors] = cases[-1]
    failed = any(c[phase]["status"] != "ok" for c in cases for phase in ("baseline", "proposed"))
    # Assess each uncertainty sample across ALL operating scenarios. A mix of
    # operating scenarios alone does not mean uncertainty changed the verdict.
    sample_verdicts = [{"load_multiplier": m, "within_limits": None if failed else all(
        c["proposed"]["within_limits"] for c in cases if c["load_multiplier"] == m)} for m in multipliers]
    if failed:
        robustness = "indeterminate"
    elif all(s["within_limits"] for s in sample_verdicts):
        robustness = "within_limits_all_samples"
    elif not any(s["within_limits"] for s in sample_verdicts):
        robustness = "violation_all_samples"
    else:
        robustness = "mixed_across_samples"
    study_input = study.model_dump(mode="json")
    if not study_input["existing"]:
        del study_input["existing"]     # keeps hashes of studies made before queues existed
    payload = {"input": study_input, "network": network_detail(study.network_id), "scenarios": scenarios,
               "solver": solver_settings(base), "engine_version": __version__, "equipment_digest": EQUIPMENT_DIGEST,
               "pandapower_version": pp.__version__,
               "numpy_version": np.__version__, "python_version": platform.python_version()}
    return {"schema_version": "1.0", "status": "error" if failed else "ok",
            "provenance": {"study_hash": _hash(payload), **payload}, "cases": cases,
            "summary": {"robustness": robustness, "sample_verdicts": sample_verdicts,
                "next_information": "Resolve failed calculations or invalid model data before interpreting demand sensitivity." if robustness == "indeterminate" else
                    "Verify coincident household demand: the decision changes among sampled demand assumptions." if robustness == "mixed_across_samples" else
                    "No demand-driven decision reversal demonstrated by the selected samples; other uncertainties remain untested.",
                "verdict_label": "Engineering review required; no connection approval."},
            "limitations": LIMITATIONS,
            "constraint_ranking": "controlling_constraint selects the smallest margin/limit across checks; this dimensionless display heuristic is not an engineering risk score. Inspect all violations.",
            "sign_convention": "EV positive P/Q consumes; PV positive P/Q injects. Values are total three-phase kW/kvar."}
