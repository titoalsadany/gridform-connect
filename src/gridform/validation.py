"""Does the tool give credible answers on more than one network?

The same checks and the same standard requests are run on every packaged network.
Three of the checks compare the engine with something it does not share code with:
a second pandapower algorithm (backward/forward sweep instead of Newton-Raphson), a
short independent sweep written here in plain numpy, and the conservation of power.
"""
from copy import deepcopy
from functools import lru_cache
from hashlib import sha256
from importlib.metadata import version
import json
import platform
from pathlib import Path

import numpy as np
import pandapower as pp

from . import engine, hosting
from .models import StudyInput, StudyLimits, UncertaintySweep
from .network import URBAN_ID, VILLAGE_ID, build_network, model_fingerprint, study_profile, topology

NETWORKS = (VILLAGE_ID, URBAN_ID, "five_house_v1")
STANDARD = (("ev", 11), ("ev", 22), ("pv", 10), ("pv", 30))
_FILE = Path(__file__).parent / "data" / "validation.json"
HOLDS = "within_limits_all_samples"


def _base_cases(network_id):
    """The operating cases of the study profile, without any request."""
    profile = study_profile(network_id)
    sweep = profile["sweep"]
    for scenario in profile["scenarios"]:
        for multiplier in np.linspace(sweep["load_scale_min"], sweep["load_scale_max"], sweep["samples"]):
            net = build_network(network_id)
            net.load["p_mw"] *= scenario["load_scale"] * multiplier
            net.load["q_mvar"] *= scenario.get("q_load_scale", scenario["load_scale"]) * multiplier
            net.sgen[["p_mw", "q_mvar"]] *= scenario["pv_scale"]
            if "source_vm_pu" in scenario:
                net.ext_grid["vm_pu"] = scenario["source_vm_pu"]
            yield net


def independent_sweep(net, tolerance=1e-12):
    """Backward/forward sweep on the radial tree in per unit, sharing no code with pandapower's solvers.

    Series impedances only: cable capacitance and the transformer's no-load branch are left
    out, which is why the result differs from the full model in the fourth decimal place.
    """
    base_mva = 1.0
    trafo = net.trafo.iloc[0]
    hv, lv = int(trafo.hv_bus), int(trafo.lv_bus)
    z_k = trafo.vk_percent / 100 * base_mva / trafo.sn_mva
    r_k = trafo.vkr_percent / 100 * base_mva / trafo.sn_mva
    tap = 1.0
    if "tap_pos" in net.trafo and trafo.tap_pos == trafo.tap_pos:
        tap = 1 + (trafo.tap_pos - trafo.tap_neutral) * trafo.tap_step_percent / 100
    children, impedance = {}, {lv: complex(r_k, (z_k ** 2 - r_k ** 2) ** 0.5)}
    links = {}
    for row in net.line.itertuples():
        z = complex(row.r_ohm_per_km, row.x_ohm_per_km) * row.length_km / row.parallel / (net.bus.at[row.from_bus, "vn_kv"] ** 2 / base_mva)
        links.setdefault(row.from_bus, []).append((row.to_bus, z))
        links.setdefault(row.to_bus, []).append((row.from_bus, z))
    order, parent, queue = [lv], {lv: hv}, [lv]
    while queue:
        bus = queue.pop(0)
        for other, z in links.get(bus, []):
            if other not in parent:
                parent[other], impedance[other] = bus, z
                children.setdefault(bus, []).append(other)
                order.append(other)
                queue.append(other)
    power = {bus: 0j for bus in order}
    for row in net.load.itertuples():
        power[row.bus] += complex(row.p_mw, row.q_mvar) * row.scaling
    for row in net.sgen.itertuples():
        power[row.bus] -= complex(row.p_mw, row.q_mvar) * row.scaling
    source = float(net.ext_grid.vm_pu.iloc[0]) / tap * trafo.vn_lv_kv / net.bus.at[lv, "vn_kv"] * net.bus.at[hv, "vn_kv"] / trafo.vn_hv_kv
    voltage = {bus: complex(source, 0) for bus in order}
    for _ in range(200):
        current = {bus: np.conj(power[bus] / voltage[bus]) for bus in order}
        for bus in reversed(order):                         # backward: add up branch currents
            for child in children.get(bus, []):
                current[bus] += current[child]
        change = 0.0
        for bus in order:                                   # forward: voltage drop from the source
            upstream = complex(source, 0) if bus == lv else voltage[parent[bus]]
            new = upstream - impedance[bus] * current[bus]
            change = max(change, abs(new - voltage[bus]))
            voltage[bus] = new
        if change < tolerance:
            break
    return {bus: abs(v) for bus, v in voltage.items()}


def _far_home(network_id):
    topo = topology(network_id)
    longest = max(topo["feeders"], key=lambda f: f["far_end_m"])
    homes = [b for b in topo["buses"] if b["kind"] == "home" and b["feeder"] == longest["id"]]
    return max(homes, key=lambda b: b["dist_m"]), min(homes, key=lambda b: b["dist_m"]), longest


def _assess(network_id, kind, bus, kw, limits, sweep):
    return engine.assess(StudyInput(network_id=network_id, limits=limits, uncertainty=sweep,
                                    request={"kind": kind, "bus_id": bus, "p_kw": kw}))


def validate(network_id):
    profile = study_profile(network_id)
    limits, sweep = StudyLimits(**profile["limits"]), UncertaintySweep(**profile["sweep"])
    topo = topology(network_id)
    far, near, feeder = _far_home(network_id)
    checks = []

    def check(key, title, value, unit, passed, detail):
        checks.append({"key": key, "title": title, "value": value, "unit": unit, "pass": bool(passed), "detail": detail})

    residual = second = own = 0.0
    for net in _base_cases(network_id):
        solved = engine.solve_case(net, limits)
        residual = max(residual, abs(solved["power_balance"]["residual_kw"]) * 1000)
        nr = np.array([b["vm_pu"] for b in solved["buses"]])
        other = build_network(network_id)
        for table in ("load", "sgen", "ext_grid"):
            other[table] = net[table].copy()
        pp.runpp(other, **{**engine.solver_settings(other), "algorithm": "bfsw", "max_iteration": 200})
        second = max(second, float(np.abs(other.res_bus.vm_pu.to_numpy() - nr).max()))
        sweep_v = independent_sweep(net)
        own = max(own, max(abs(sweep_v[i] - nr[list(net.bus.index).index(i)]) for i in sweep_v))
    check("power_balance", "Power is conserved", round(residual, 6), "W", residual < 0.01,
          "Source + solar − demand − losses, largest remainder over the base cases.")
    check("second_solver", "A second algorithm agrees", float(f"{second:.2g}"), "p.u.", second < 1e-6,
          "Largest voltage difference between Newton-Raphson and pandapower's backward/forward sweep.")
    check("independent", "An independent calculation agrees", float(f"{own:.2g}"), "p.u.", own < 2e-3,
          "Largest voltage difference to a 40-line numpy sweep that uses only series impedances.")

    def worst(result, pick):
        return pick(pick(b["vm_pu"] for b in c["proposed"]["buses"]) for c in result["cases"])
    lows = [worst(_assess(network_id, "ev", far["id"], kw, limits, sweep), min) for kw in (0.1, 5.5, 11, 22)]
    highs = [worst(_assess(network_id, "pv", far["id"], kw, limits, sweep), max) for kw in (0.1, 5, 10, 30)]
    monotonic = all(a > b for a, b in zip(lows, lows[1:])) and all(a < b for a, b in zip(highs, highs[1:]))
    check("monotonic", "More power always moves the voltage further", f"{lows[0]:.4f} → {lows[-1]:.4f}", "p.u.", monotonic,
          f"Lowest voltage with a 0.1, 5.5, 11 and 22 kW charger at {far['id']}; solar is tested the same way upward.")

    cap = (hosting._shipped(network_id) or hosting.compute(network_id))["ev"][far["id"]]
    fits = cap == 0 or _assess(network_id, "ev", far["id"], cap, limits, sweep)["summary"]["robustness"] == HOLDS
    next_fails = cap >= hosting.CAP_KW or _assess(network_id, "ev", far["id"], cap + 1, limits, sweep)["summary"]["robustness"] != HOLDS
    check("capacity_edge", "The capacity map is exact at its edge", cap, "kW", fits and next_fails,
          f"{far['id']}: {cap} kW fits" + (" (the map's upper end)." if cap >= hosting.CAP_KW else f" and {cap + 1} kW does not."))

    first, again = (_assess(network_id, "ev", far["id"], 11, limits, sweep) for _ in range(2))
    check("reproducible", "The same input gives the same result", first["provenance"]["study_hash"][:8], "hash",
          first == again, "Two runs of one request: identical numbers and identical study hash.")

    standard = []
    for kind, kw in STANDARD:
        result = _assess(network_id, kind, far["id"], kw, limits, sweep)
        relevant = "high_demand" if kind == "ev" else "high_generation"      # the case this device type stresses
        binding = min((c["proposed"]["controlling_constraint"] for c in result["cases"] if c["scenario"] == relevant),
                      key=lambda c: c["normalized_margin"])
        standard.append({"kind": kind, "p": kw, "bus": far["id"], "rob": result["summary"]["robustness"],
                         "limit_kind": binding["kind"], "element": binding["element"], "value": round(binding["value"], 4),
                         "limit": binding["limit"], "unit": binding["unit"],
                         "margin_pp": round(binding["margin"] * (100 if binding["unit"] == "pu" else 1), 2)})
    capacity = hosting._shipped(network_id) or hosting.compute(network_id)
    return {"network": network_id, "name": topo["name"], "model_hash": topo["model_hash"], "homes": topo["totals"]["homes"],
            "feeders": len(topo["feeders"]), "transformer_kva": topo["station"]["sn_kva"], "cable_m": topo["totals"]["cable_m"],
            "far_home": {"id": far["id"], "dist_m": far["dist_m"], "feeder": feeder["id"]},
            "capacity_kw": {kind: {"min": min(capacity[kind].values()), "median": float(np.median(list(capacity[kind].values()))),
                                   "max": max(capacity[kind].values())} for kind in ("ev", "pv")},
            "cap_kw": hosting.CAP_KW, "checks": checks, "standard": standard,
            "passed": sum(c["pass"] for c in checks), "total": len(checks)}


def _context():
    root = Path(__file__).parent
    sources = {p.name: sha256(p.read_bytes()).hexdigest() for p in sorted(root.glob("*.py"))}
    hosting_data = {p.name: sha256(p.read_bytes()).hexdigest()
                    for p in sorted((root / "data").glob("hosting_*.json"))}
    return {
        "schema": 1,
        "runtime": {"python": platform.python_version(), "system": platform.system(),
                    "machine": platform.machine(), **{name: version(name) for name in
                    ("pandapower", "numpy", "pandas", "scipy", "pydantic")}},
        "sources": sources,
        "equipment": engine.EQUIPMENT_DIGEST,
        "hosting": hosting_data,
        "models": {n: model_fingerprint(build_network(n)) for n in NETWORKS},
        "profiles": {n: study_profile(n) for n in NETWORKS},
    }


def compute():
    context = _context()
    return {"engine": engine.__version__, "pandapower": pp.__version__, "context": context,
            "networks": [validate(n) for n in NETWORKS]}


@lru_cache(maxsize=1)
def _fresh(context_json):
    result = compute()
    if result["context"] != json.loads(context_json):
        raise ValueError("Validation inputs changed during calculation; run the check again")
    return result


def validation(recompute=False):
    """Reuse evidence only for matching models, definitions and runtime versions."""
    context = _context()
    if not recompute and _FILE.exists():
        try:
            cached = json.loads(_FILE.read_text())
        except (OSError, ValueError):
            cached = {}
        if isinstance(cached, dict) and cached.get("context") == context:
            return {**cached, "calculated": "shipped with this version"}
    key = json.dumps(context, sort_keys=True, separators=(",", ":"), allow_nan=False)
    if recompute:
        _fresh.cache_clear()
    return {**deepcopy(_fresh(key)), "calculated": "just now"}


if __name__ == "__main__":                            # python -m gridform.validation -> rebuild the shipped file
    _FILE.write_text(json.dumps(compute(), separators=(",", ":")))
    print("wrote", _FILE)
