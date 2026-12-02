"""Calculated fix options for a connection request that leaves the selected limits.

Every option is a real engine run. Nothing is suggested without its own result,
and an option that does not hold is still returned, marked as such.
"""
import math

from . import engine
from .batch import KIND_LABEL, _compact, _key, house_number
from .models import MAX_MEASURES, ConnectionRequest, Measure, StudyInput, StudyLimits, UncertaintySweep
from .network import REINFORCED_ID, build_network, study_profile

DIM_KW = 4.2            # guaranteed minimum for controllable devices under §14a EnWG
COS_PHI = 0.90          # illustrative inverter setting; not a statement of any connection rule
HOLDS = "within_limits_all_samples"


def _run(request, limits, network_id, measures=(), sweep=None, existing=()):
    sweep = sweep or UncertaintySweep(**study_profile(network_id)["sweep"])
    result = engine.assess(StudyInput(network_id=network_id, request=request, limits=limits,
                                      uncertainty=sweep, measures=measures, existing=existing))
    ok = result["status"] == "ok"
    return {"bus": request.bus_id, "kind": request.kind, "p": request.p_kw, "q": round(request.q_kvar, 2),
            "label": f"{request.p_kw:g} kW {KIND_LABEL[request.kind]} at House {house_number(request.bus_id)}",
            "network": network_id, "measures": [m.model_dump(mode="json") for m in measures],
            "hash": result["provenance"]["study_hash"][:8],
            "rob": result["summary"]["robustness"], "holds": result["summary"]["robustness"] == HOLDS,
            "cases": {_key(c): _compact(c["proposed"]) for c in result["cases"]} if ok else {},
            "base": {_key(c): _compact(c["baseline"]) for c in result["cases"]} if ok else {}}


def _largest_power(request, limits, network_id, existing=(), applied=(), sweep=None, progress=None):
    """Largest power in 0.1 kW steps that holds in every case, or None if even zero does not.
    progress: called with no arguments after each engine run."""
    def holds(tenths):
        scale = tenths / max(request.p_kw * 10, 1e-9)
        trial = request.model_copy(update={"p_kw": tenths / 10, "q_kvar": request.q_kvar * scale})
        run = _run(trial, limits, network_id, tuple(applied), sweep, existing=existing)
        if progress is not None:
            progress()
        return run
    if not holds(0)["holds"]:
        return None
    low, high, best = 0, int(math.floor(request.p_kw * 10)), None
    while high - low > 1:
        middle = (low + high) // 2
        run = holds(middle)
        if run["holds"]:
            low, best = middle, run
        else:
            high = middle
    return best


def _voltage_problem(original, limits):
    """'low', 'high' or None: which side of the voltage band the request leaves."""
    low = any(v < limits.min_voltage_pu for case in original["cases"].values() for v in case["V"])
    high = any(v > limits.max_voltage_pu for case in original["cases"].values() for v in case["V"])
    return "low" if low and not high else "high" if high and not low else None


def fixes_for(request: ConnectionRequest, limits=None, network_id="five_house_v1", existing=(), applied=(), sweep=None):
    """Fix options on the network as it stands: with requests approved earlier in a queue and
    with measures (a tap step) the auto mode already took. sweep: the load samples (None: the network's default range)."""
    sweep = sweep or UncertaintySweep(**study_profile(network_id)["sweep"])
    limits = limits or StudyLimits(**study_profile(network_id)["limits"])
    existing, applied = tuple(existing), tuple(applied)
    original = _run(request, limits, network_id, applied, sweep, existing=existing)
    options = []

    def add(key, title, why, run):
        options.append({"key": key, "title": title, "why": why, **run})

    if not original["holds"] and original["cases"]:
        best = _largest_power(request, limits, network_id, existing, applied, sweep)
        if best and best["p"] >= 0.5:
            add("limit_power", f"Limit the device to {best['p']:g} kW",
                "The largest power, in 0.1 kW steps, that stays inside the limits in every tested case.", best)
        if request.kind == "ev" and request.p_kw > DIM_KW:
            add("dim", f"Let the operator dim it to {DIM_KW:g} kW when the grid is stressed",
                "German rule §14a allows temporary dimming of chargers to no less than 4.2 kW. This checks the dimmed state.",
                _run(request.model_copy(update={"p_kw": DIM_KW, "q_kvar": 0}), limits, network_id, applied, sweep, existing=existing))
        if request.kind == "pv":
            q = -request.p_kw * math.tan(math.acos(COS_PHI))
            add("reactive", f"Inverter absorbs reactive power (cos φ {COS_PHI:.2f})",
                "Absorbing reactive power lowers the voltage rise a little. It also increases cable current.",
                _run(request.model_copy(update={"q_kvar": max(q, -100)}), limits, network_id, applied, sweep, existing=existing))
        # A study takes at most MAX_MEASURES grid measures: an option that would add one more is not offered.
        room = len(applied) < MAX_MEASURES
        if not network_id.startswith("five_house") and room:
            add("parallel_cable", "Lay a second cable from the station to this house",
                "Two cables in parallel halve the resistance on the way to the house, so less voltage is lost.",
                _run(request, limits, network_id, applied + (Measure(kind="parallel_cable", to_bus=request.bus_id),), sweep, existing=existing))
            problem = _voltage_problem(original, limits)
            trafo = build_network(network_id).trafo.iloc[0]
            step = -1 if problem == "low" else 1 if problem == "high" else 0
            has_tap = "tap_pos" in build_network(network_id).trafo and trafo.tap_pos == trafo.tap_pos
            if step and has_tap and not any(m.kind == "tap_step" for m in applied) and int(trafo.tap_min) <= int(trafo.tap_pos) + step <= int(trafo.tap_max):
                percent = float(trafo.tap_step_percent)
                add("tap", f"Move the transformer tap one step ({'raise' if step < 0 else 'lower'} the village voltage by about {percent:g} %)",
                    "The station transformer can shift every voltage in the village up or down. It helps one worst case and costs margin in the other.",
                    _run(request, limits, network_id, applied + (Measure(kind="tap_step", steps=step),), sweep, existing=existing))
        elif network_id.startswith("five_house"):
            add("reinforce", "Replace the street cable with a larger one (150 mm²)",
                "A thicker cable has about a third of the resistance, so less voltage is lost along the street.",
                _run(request, limits, REINFORCED_ID, sweep=sweep, existing=existing))
        options.sort(key=lambda o: not o["holds"])
    return {"original": original, "fixes": options,
            "note": "Each option is its own calculation. Engineering review required; no connection approval."}
