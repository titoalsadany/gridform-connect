"""Two connection rules for low-voltage networks, checked with power flow.

voltage_change: VDE-AR-N 4105 limits the voltage change caused by all generating plants to 3 %.
phase_check: a single-phase connection may not exceed 4.6 kVA; an unbalanced power flow shows
what one phase carrying the device does to the phase voltages and the voltage unbalance.
"""
import math
from copy import deepcopy

import numpy as np
import pandapower as pp
from pandapower.pf.runpp_3ph import runpp_3ph
from pandapower.powerflow import LoadflowNotConverged

from . import engine, sequence, validation
from .models import ConnectionRequest, StudyLimits
from .network import build_network, connection_buses, study_profile

LIMIT_PERCENT = 3.0
SEARCH_STEP_KW, SEARCH_MAX_KW = 0.5, 60.0
SINGLE_PHASE_KVA = 4.6
UNBALANCE_LIMIT_PERCENT = 2.0
PHASES = ("A", "B", "C")
RATED = {"pv_scale": 1.0}
VOLTAGE_CHANGE_ASSUMPTIONS = [
    "The voltage change is compared with the same network with every generator switched off.",
    "Household demand is at its lowest sampled level of the high-generation case. The 20 kV source keeps that case's voltage.",
    "Existing and requested solar plants run at full rated power, not at the 95 % of the high-generation case.",
    "EV chargers approved earlier are left out. A charger that is not running gives the larger voltage change.",
    "The voltage change is given in percent of the nominal voltage and taken from a balanced power flow, not from the rule's short-circuit formula.",
    "The largest solar size is searched in 0.5 kW steps up to 60 kW, with the power factor of the request.",
]
PHASE_ASSUMPTIONS = [
    "The 4.6 kVA limit comes from VDE-AR-N 4105 for generators and VDE-AR-N 4100 for loads. It is checked with the rated apparent power.",
    "Single-phase: the request is connected between phase A and neutral. Households and earlier approved requests stay balanced.",
    "The voltage limits apply to each phase-to-neutral voltage. Cable and transformer loading are not checked here.",
    "Voltage unbalance is the negative- to positive-sequence voltage ratio. The check uses 2 % as a screening value, taken from the EN 50160 supply-voltage characteristic (10-minute values, 95 % of a week); EN 50160 does not set it as a planning level.",
]


def _check_buses(network_id, request, existing):
    allowed = set(connection_buses(network_id))
    if request.bus_id not in allowed or any(d.bus_id not in allowed for d in existing):
        raise ValueError("Connection bus is not supported by the selected network")


def _cases(network_id, measures):
    """The study cases as engine.assess enumerates them: (scenario, load multiplier, net with measures)."""
    profile = study_profile(network_id)
    sweep = profile["sweep"]
    labels = [(s, float(m)) for s in profile["scenarios"]
              for m in np.linspace(sweep["load_scale_min"], sweep["load_scale_max"], sweep["samples"])]
    for (scenario, multiplier), net in zip(labels, validation._base_cases(network_id)):
        engine.apply_measures(net, measures)
        yield scenario, multiplier, net


def _voltages(net):
    result = engine.solve_case(net)
    if result["status"] != "ok":
        raise ValueError(f"The power flow could not be solved: {result['error']}")
    return {bus["id"]: bus["vm_pu"] for bus in result["buses"]}


def _rise(off, on):
    bus = max(on, key=lambda b: on[b] - off[b])
    return {"max_rise_percent": (on[bus] - off[bus]) * 100, "bus": bus}


def voltage_change(network_id, request: ConnectionRequest, existing=(), measures=()):
    """The 3 % rule: voltage change at every bus caused by all generation, without and with the request."""
    if request.kind == "ev":
        return {"applies": False, "reason": "The 3 % voltage change rule applies to generating plants. An EV charger is a load."}
    _check_buses(network_id, request, existing)
    generation = [(s, m, net) for s, m, net in _cases(network_id, measures) if s["id"] == "high_generation"]
    scenario, multiplier, base = min(generation, key=lambda case: case[1])
    rated = build_network(network_id).sgen[["p_mw", "q_mvar"]]
    off = deepcopy(base)
    off.sgen[["p_mw", "q_mvar"]] = 0.0
    base.sgen[["p_mw", "q_mvar"]] = rated
    for number, device in enumerate((d for d in existing if d.kind == "pv"), start=1):
        engine._add_device(base, device, RATED, f"approved_{number}")
    reference = _voltages(off)

    def with_request(p_kw):
        q_kvar = request.q_kvar * p_kw / request.p_kw if request.p_kw else 0.0
        net = deepcopy(base)
        engine._add_device(net, ConnectionRequest(kind="pv", bus_id=request.bus_id, p_kw=p_kw, q_kvar=q_kvar),
                           RATED, "connection_request")
        return _rise(reference, _voltages(net))

    before, after = _rise(reference, _voltages(base)), with_request(request.p_kw)
    steps = int(round(SEARCH_MAX_KW / SEARCH_STEP_KW))
    if with_request(SEARCH_MAX_KW)["max_rise_percent"] <= LIMIT_PERCENT:
        largest = steps
    elif before["max_rise_percent"] > LIMIT_PERCENT:
        largest = 0
    else:
        low, high = 0, steps                    # rise(low) holds, rise(high) does not
        while high - low > 1:
            middle = (low + high) // 2
            if with_request(middle * SEARCH_STEP_KW)["max_rise_percent"] <= LIMIT_PERCENT:
                low = middle
            else:
                high = middle
        largest = low
    return {"applies": True, "rule": "VDE-AR-N 4105: voltage change from all generating plants at most 3 %",
            "limit_percent": LIMIT_PERCENT, "scenario": scenario["id"], "load_multiplier": multiplier,
            "source_vm_pu": float(base.ext_grid.vm_pu.iloc[0]),
            "before": {**before, "holds": before["max_rise_percent"] <= LIMIT_PERCENT},
            "after": {**after, "holds": after["max_rise_percent"] <= LIMIT_PERCENT},
            "added_by_request_pp": after["max_rise_percent"] - before["max_rise_percent"],
            "holds": after["max_rise_percent"] <= LIMIT_PERCENT,
            "largest_pv_kw": largest * SEARCH_STEP_KW, "largest_pv_capped": largest == steps,
            "assumptions": VOLTAGE_CHANGE_ASSUMPTIONS}


def _single_phase(net, request, scenario, name):
    """Phase A only. PV follows the scenario's solar level; an EV charger runs at its full rating, as in engine._add_device."""
    bus = int(net.bus.index[net.bus.name == request.bus_id][0])
    scale = scenario["pv_scale"] if request.kind == "pv" else 1
    creator = pp.create_asymmetric_sgen if request.kind == "pv" else pp.create_asymmetric_load
    creator(net, bus, p_a_mw=request.p_kw / 1000 * scale, q_a_mvar=request.q_kvar / 1000 * scale, name=name)


def _solve_3ph(net, limits, label):
    try:
        runpp_3ph(net, numba=False)
    except (LoadflowNotConverged, KeyError, IndexError, ValueError, ZeroDivisionError, np.linalg.LinAlgError) as exc:
        raise ValueError(f"The unbalanced power flow did not converge in the {label} case. The network may be too weak for this request.") from exc
    res = net.res_bus_3ph
    names = [str(net.bus.at[i, "name"]) for i in res.index]
    vm = res[["vm_a_pu", "vm_b_pu", "vm_c_pu"]].to_numpy(dtype=float)
    unbalance = res.unbalance_percent.to_numpy(dtype=float)
    if not np.isfinite(vm).all() or not np.isfinite(unbalance).all():
        raise ValueError("The unbalanced power flow gave non-finite results.")
    low, high, worst = np.unravel_index(vm.argmin(), vm.shape), np.unravel_index(vm.argmax(), vm.shape), int(unbalance.argmax())
    lowest = {"vm_pu": float(vm[low]), "phase": PHASES[low[1]], "bus": names[low[0]]}
    highest = {"vm_pu": float(vm[high]), "phase": PHASES[high[1]], "bus": names[high[0]]}
    within = lowest["vm_pu"] >= limits.min_voltage_pu and highest["vm_pu"] <= limits.max_voltage_pu
    return {"lowest": lowest, "highest": highest, "max_unbalance_percent": float(unbalance[worst]),
            "unbalance_bus": names[worst], "within_limits": bool(within),
            "unbalance_ok": bool(unbalance[worst] <= UNBALANCE_LIMIT_PERCENT)}


def _summary(cases, variant):
    results = [(c, c[variant]) for c in cases]
    label = lambda c: {"scenario": c["scenario"], "load_multiplier": c["load_multiplier"]}
    low_case, low = min(results, key=lambda r: r[1]["lowest"]["vm_pu"])
    high_case, high = max(results, key=lambda r: r[1]["highest"]["vm_pu"])
    unb_case, unb = max(results, key=lambda r: r[1]["max_unbalance_percent"])
    within, balanced = all(r["within_limits"] for _, r in results), all(r["unbalance_ok"] for _, r in results)
    return {"lowest": {**low["lowest"], **label(low_case)}, "highest": {**high["highest"], **label(high_case)},
            "max_unbalance_percent": unb["max_unbalance_percent"], "unbalance_bus": unb["unbalance_bus"], "unbalance_case": label(unb_case),
            "within_limits": within, "unbalance_ok": balanced, "holds": within and balanced}


def phase_check(network_id, request: ConnectionRequest, phases=1, existing=(), measures=(), limits=None):
    """Single-phase rule and an unbalanced power flow per study case, single-phase against three-phase."""
    if phases not in (1, 3):
        raise ValueError("phases must be 1 or 3")
    _check_buses(network_id, request, existing)
    limits = limits or StudyLimits(**study_profile(network_id)["limits"])
    apparent = math.hypot(request.p_kw, request.q_kvar)
    rule = {"standard": "VDE-AR-N 4105" if request.kind == "pv" else "VDE-AR-N 4100", "limit_kva": SINGLE_PHASE_KVA,
            "apparent_power_kva": apparent, "phases": phases, "holds": phases == 3 or apparent <= SINGLE_PHASE_KVA}
    variants = ("single_phase", "three_phase") if phases == 1 else ("three_phase",)
    cases = []
    for scenario, multiplier, net in _cases(network_id, measures):
        for number, device in enumerate(existing, start=1):
            engine._add_device(net, device, scenario, f"approved_{number}")
        engine.preflight(net)
        sequence.add_sequence_data(net)
        case = {"scenario": scenario["id"], "load_multiplier": multiplier}
        for variant in variants:
            solved = deepcopy(net)
            (_single_phase if variant == "single_phase" else engine._add_device)(solved, request, scenario, "connection_request")
            case[variant] = _solve_3ph(solved, limits, f"{scenario['id'].replace('_', '-')} {variant.replace('_', '-')}")
        cases.append(case)
    summary = {variant: _summary(cases, variant) if variant in variants else None for variant in ("single_phase", "three_phase")}
    chosen = summary[variants[0]]
    return {"rule": rule, "phases": phases, "limits": limits.model_dump(), "unbalance_limit_percent": UNBALANCE_LIMIT_PERCENT,
            "cases": cases, "summary": summary, "holds": rule["holds"] and chosen["holds"],
            "assumptions": PHASE_ASSUMPTIONS + list(sequence.ASSUMPTIONS.values())}
