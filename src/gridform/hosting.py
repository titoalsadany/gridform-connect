"""Hosting capacity: the largest single new device each connection point can take.

For one bus and one device type this is the largest power, in whole kW up to a cap,
for which the request holds in every tested case when nothing else is added.
The search runs on the one case that binds for that device type and the answer is
then confirmed with the full engine, so a published value is always a verified one.

A network without a shipped result is calculated in a background thread, one calculation per network at a time,
outside the server's calculation lock (it can take many minutes); until it is done hosting_capacity answers None.
"""
import json
import threading
from copy import deepcopy
from pathlib import Path

import pandapower as pp

from . import engine
from .models import StudyInput, StudyLimits, UncertaintySweep
from .network import SIMBENCH, VILLAGE_ID, build_network, connection_buses, is_simbench, model_fingerprint, study_profile

CAP_KW = 60
HOLDS = "within_limits_all_samples"
COMPUTING = "The capacity map for this network is being calculated (about 20 minutes the first time)."

_results = {}       # network_id -> result, for this process
_jobs = {}          # network_id -> the thread calculating it
_failed = {}        # network_id -> why the last calculation failed, said once
_guard = threading.Lock()


def _cache(network_id):
    return Path(__file__).parent / "data" / f"hosting_{SIMBENCH[network_id]['stem']}.json"


def _binding_case(network_id, kind, profile):
    """The network in the operating case that limits this device type first."""
    scenario = profile["scenarios"][0 if kind == "ev" else 1]
    sweep = profile["sweep"]
    multiplier = sweep["load_scale_max"] if kind == "ev" else sweep["load_scale_min"]
    net = build_network(network_id)
    net.load["p_mw"] *= scenario["load_scale"] * multiplier
    net.load["q_mvar"] *= scenario.get("q_load_scale", scenario["load_scale"]) * multiplier
    net.sgen[["p_mw", "q_mvar"]] *= scenario["pv_scale"]
    if "source_vm_pu" in scenario:
        net.ext_grid["vm_pu"] = scenario["source_vm_pu"]
    return net, (scenario["pv_scale"] if kind == "pv" else 1)


def _holds_in_binding_case(case, power_scale, bus_index, kind, kw, limits):
    trial = deepcopy(case)
    creator = pp.create_sgen if kind == "pv" else pp.create_load
    creator(trial, bus_index, p_mw=kw / 1000 * power_scale, q_mvar=0, name="connection_request")
    return engine.solve_case(trial, limits)["within_limits"] is True


def capacity(network_id, bus_id, kind, profile=None, binding=None):
    profile = profile or study_profile(network_id)
    limits, sweep = StudyLimits(**profile["limits"]), UncertaintySweep(**profile["sweep"])
    case, power_scale = binding or _binding_case(network_id, kind, profile)
    index = int(case.bus.index[case.bus.name == bus_id][0])
    low, high = 0, CAP_KW + 1                       # invariant: low holds (or is 0), high does not
    while high - low > 1:
        middle = (low + high) // 2
        if _holds_in_binding_case(case, power_scale, index, kind, middle, limits):
            low = middle
        else:
            high = middle

    def confirmed(kw):
        result = engine.assess(StudyInput(network_id=network_id, limits=limits, uncertainty=sweep,
                                          request={"kind": kind, "bus_id": bus_id, "p_kw": kw}))
        return result["summary"]["robustness"] == HOLDS
    while low > 0 and not confirmed(low):
        low -= 1
    return low


def compute(network_id):
    profile = study_profile(network_id)
    out = {"network": network_id, "model_hash": model_fingerprint(build_network(network_id)),
           "profile": profile, "cap_kw": CAP_KW, "step_kw": 1, "ev": {}, "pv": {}}
    for kind in ("ev", "pv"):
        binding = _binding_case(network_id, kind, profile)
        for bus in connection_buses(network_id):
            out[kind][bus] = capacity(network_id, bus, kind, profile, binding)
    return out


def _shipped(network_id):
    """The result in the data cache file of a packaged network when it still matches the model, else None."""
    if not is_simbench(network_id) or not _cache(network_id).exists():
        return None
    cached = json.loads(_cache(network_id).read_text())
    current = model_fingerprint(build_network(network_id))
    if cached.get("model_hash") == current and cached.get("profile") == study_profile(network_id):
        return cached
    return None


def _run(network_id):
    try:
        result = compute(network_id)
    except Exception as exc:  # noqa: BLE001 - reported to the next request instead of lost with the thread
        with _guard:
            _failed[network_id] = str(exc) or type(exc).__name__
            _jobs.pop(network_id, None)
        return
    if is_simbench(network_id):
        try:
            _cache(network_id).write_text(json.dumps(result, separators=(",", ":")))
        except OSError:
            pass                                   # a read-only install keeps the result in memory only
    with _guard:
        _results[network_id] = result
        _jobs.pop(network_id, None)


def hosting_capacity(network_id, wait=0.0):
    """The shipped result when it still matches the model, else the calculated one; None while it is calculated.

    The first call without a result starts the background calculation and waits up to `wait` seconds for it.
    A failed calculation raises RuntimeError once; the next call starts it again.
    """
    with _guard:
        if network_id in _results:
            return _results[network_id]
    shipped = _shipped(network_id)
    with _guard:
        if shipped is not None:
            _results[network_id] = shipped
            return shipped
        if network_id in _failed:
            raise RuntimeError(_failed.pop(network_id))
        job = _jobs.get(network_id)
        if job is None:
            job = _jobs[network_id] = threading.Thread(target=_run, args=(network_id,), name=f"hosting-{network_id}", daemon=True)
            job.start()
    job.join(wait)
    with _guard:
        return _results.get(network_id)


if __name__ == "__main__":                           # python -m gridform.hosting  -> rebuild the shipped file
    import sys
    for target in sys.argv[1:] or [VILLAGE_ID]:
        _cache(target).write_text(json.dumps(compute(target), separators=(",", ":")))
        print("wrote", _cache(target))
