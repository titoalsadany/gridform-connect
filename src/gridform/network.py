"""Allowlisted study networks: a synthetic five-house feeder and a packaged SimBench village.

Neither is an operator network. The village is derived from the public SimBench
benchmark (ODbL); see THIRD_PARTY_NOTICES.md and scripts/build_simbench_snapshot.py.
"""
import json
import math
import re
from copy import deepcopy
from contextvars import ContextVar
from hashlib import sha256
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandapower as pp

VILLAGE_ID = "simbench_rural3_v1"
URBAN_ID = "simbench_urban6_v1"
# Packaged SimBench networks: id -> file stem and display texts. The 2024 and 2034 networks are
# SimBench's future scenarios 1 and 2 of the same grids: same cables, more devices. See docs/simbench.md.
SIMBENCH = {
    VILLAGE_ID: {"stem": "simbench_rural3", "name": "SimBench rural village (118 connection points)", "place": "village"},
    URBAN_ID: {"stem": "simbench_urban6", "name": "SimBench urban district (53 connection points, 111 customers)", "place": "district"},
    "simbench_rural3_2024_v1": {"stem": "simbench_rural3_2024", "name": "Village · 2024 scenario", "place": "village"},
    "simbench_rural3_2034_v1": {"stem": "simbench_rural3_2034", "name": "Village · 2034 scenario", "place": "village"},
    "simbench_urban6_2024_v1": {"stem": "simbench_urban6_2024", "name": "District · 2024 scenario", "place": "district"},
    "simbench_urban6_2034_v1": {"stem": "simbench_urban6_2034", "name": "District · 2034 scenario", "place": "district"},
}
# SimBench load-profile prefix -> device kind shown per bus (docs/simbench.md explains each).
PROFILE_KINDS = (("H0", "household"), ("HLS", "ev"), ("APLS", "ev"), ("Air", "heat_pump"), ("Soil", "heat_pump"))
_DATA = Path(__file__).parent / "data"

# Explicit parameters avoid dependence on a changing standard-type catalogue.
NETWORK_SPEC = {
    "id": "five_house_v1", "frequency_hz": 50, "source_voltage_pu": 1.0,
    "transformer": {"sn_mva": 0.1, "vn_hv_kv": 20.0, "vn_lv_kv": 0.4,
        "vk_percent": 4.0, "vkr_percent": 1.2, "pfe_kw": 0.2, "i0_percent": 0.4,
        "shift_degree": 0},
    "line": {"length_km": 0.08, "r_ohm_per_km": 0.642,
        "x_ohm_per_km": 0.083, "c_nf_per_km": 0.0, "max_i_ka": 0.142},
    "house_count": 5, "house_load_kw": 6.0, "house_load_kvar": 1.972,
    "existing_pv_kw_per_house": 3.0,
}

# Reinforcement study variant: the same feeder rebuilt with a larger aluminium cable.
# Electrical values follow the pandapower standard type "NAYY 4x150 SE" (r, x, max_i);
# capacitance is left at zero to stay consistent with the base fixture.
REINFORCED_ID = "five_house_v1_reinforced"
REINFORCED_LINE = {"length_km": 0.08, "r_ohm_per_km": 0.208, "x_ohm_per_km": 0.08,
                   "c_nf_per_km": 0.0, "max_i_ka": 0.27}


def _build_synthetic(line=None):
    """Return a fresh independent pandapower network each time."""
    spec = {**NETWORK_SPEC, "line": line or NETWORK_SPEC["line"]}
    net = pp.create_empty_network(name=spec["id"], f_hz=spec["frequency_hz"])
    hv = pp.create_bus(net, vn_kv=20, name="source")
    lv = pp.create_bus(net, vn_kv=0.4, name="lv_bus")
    pp.create_ext_grid(net, hv, vm_pu=spec["source_voltage_pu"], name="external_grid")
    pp.create_transformer_from_parameters(net, hv, lv, name="transformer_1", **spec["transformer"])
    previous = lv
    for number in range(1, spec["house_count"] + 1):
        bus = pp.create_bus(net, vn_kv=0.4, name=f"house_{number}")
        pp.create_line_from_parameters(net, previous, bus, name=f"line_{number}", **spec["line"])
        pp.create_load(net, bus, p_mw=spec["house_load_kw"]/1000,
                       q_mvar=spec["house_load_kvar"]/1000, name=f"load_{number}")
        pp.create_sgen(net, bus, p_mw=spec["existing_pv_kw_per_house"]/1000,
                       q_mvar=0, name=f"existing_pv_{number}")
        previous = bus
    return net


NETWORK_IDS = ("five_house_v1", "four_bus_example_v1", VILLAGE_ID, URBAN_ID, *[k for k in SIMBENCH if k not in (VILLAGE_ID, URBAN_ID)])

# Direct Python callers have an ephemeral registry. API requests use an owner-scoped repository.
_UPLOADS = {}
upload_scope = ContextVar("upload_scope", default=None)


def _uploaded(network_id):
    scope = upload_scope.get()
    if scope is None:
        return _UPLOADS.get(network_id)
    store, owner, cache = scope
    if network_id not in cache:
        saved = store.get_model(owner, network_id)
        cache[network_id] = None if saved is None else {
            "net": pp.from_json_string(saved[0]), "meta": saved[1]}
    return cache[network_id]


def is_upload(network_id):
    return network_id.startswith("upload_") and _uploaded(network_id) is not None


def register_upload(net, meta, original=b"", accepted=True):
    fingerprint = model_fingerprint(net)
    scope = upload_scope.get()
    if scope is None:
        network_id = "upload_" + fingerprint[:12]
        _UPLOADS[network_id] = {"net": net, "meta": meta}
        net.name = network_id
        _cached_topology.cache_clear()
    else:
        store, owner, cache = scope
        digest = sha256(f"{owner}:{fingerprint}:{meta.get('source_sha256', '')}".encode()).hexdigest()
        network_id = "upload_" + digest[:32]
        net.name = network_id
        store.save_model(owner, network_id, pp.to_json(net), meta, original, accepted)
        cache.pop(network_id, None)
    return network_id


def uploaded_networks():
    scope = upload_scope.get()
    if scope is None:
        return [{"id": k, "name": v["meta"]["name"]} for k, v in _UPLOADS.items()]
    store, owner, _ = scope
    return store.list_models(owner)


def is_simbench(network_id):
    return network_id in SIMBENCH


@lru_cache(maxsize=8)
def _snapshot(network_id):
    net = pp.from_json_string((_DATA / f"{SIMBENCH[network_id]['stem']}.json").read_text())
    net.name = network_id
    return net


@lru_cache(maxsize=8)
def snapshot_meta(network_id=VILLAGE_ID):
    return json.loads((_DATA / f"{SIMBENCH[network_id]['stem']}.meta.json").read_text())


@lru_cache(maxsize=8)
def day_profiles(network_id):
    """Two representative days of quarter-hour factors, or None when the network has no time profiles."""
    if not is_simbench(network_id):
        return None
    return json.loads((_DATA / f"{SIMBENCH[network_id]['stem']}.profiles.json").read_text())


@lru_cache(maxsize=2)
def year_profiles(network_id):
    """The whole year of quarter-hour factors by profile name, or None when the network has none."""
    path = _DATA / f"{SIMBENCH[network_id]['stem']}.year.npz" if is_simbench(network_id) else None
    if path is None or not path.exists():
        return None
    with np.load(path, allow_pickle=False) as data:
        values = data["lo"][:, None] + data["codes"] * data["step"][:, None]
        return {"start": str(data["start"]), "source": str(data["source"]), "steps": values.shape[1],
                "profiles": dict(zip(data["names"].tolist(), values)),
                "sgen_profile": dict(zip(data["sgen_names"].tolist(), data["sgen_profiles"].tolist()))}


# Operating cases and study defaults per network. SimBench networks use all six study cases the
# SimBench authors publish (net.loadcases), including their source voltages. hL and lPV keep their
# historic ids and stay first, because some checks pick "the" high-load / high-generation case by index.
# Wind_p and RES_p only scale wind and other renewable generators; SimBench LV grids have none.
# EV chargers and heat pumps are loads and scale with pload like every load; PV with PV_p; home
# batteries are assumed at 0 kW in every case (not in the load-flow model).
_FIVE_HOUSE_PROFILE = {
    "scenarios": [
        {"id": "high_demand", "load_scale": 1.0, "pv_scale": 0.0,
         "description": "100% model household demand before uncertainty; no PV; EV at full rating."},
        {"id": "high_generation", "load_scale": 0.2, "pv_scale": 1.0,
         "description": "20% household demand before uncertainty; existing and requested PV at full rating; EV at full rating."}],
    "sweep": {"load_scale_min": 0.8, "load_scale_max": 1.2, "samples": 3},
    "limits": {"min_voltage_pu": 0.95, "max_voltage_pu": 1.05,
               "max_line_loading_percent": 100, "max_transformer_loading_percent": 100},
    "limits_note": "Demo preset.",
}
_NO_WIND = " Wind at 100 % applies only to wind generators; this low-voltage grid has none."
_VILLAGE_PROFILE = {
    "scenarios": [
        {"id": "high_demand", "simbench_case": "hL", "label": "High load", "load_scale": 1.0, "pv_scale": 0.0, "source_vm_pu": 0.965,
         "description": "SimBench case hL: every customer at its individual peak, no PV, 20 kV source at 0.965 p.u."},
        {"id": "high_generation", "simbench_case": "lPV", "label": "Low load, high PV", "load_scale": 0.1, "q_load_scale": 0.122543, "pv_scale": 0.95, "source_vm_pu": 1.055,
         "description": "SimBench case lPV: 10% load, PV at 95% of rating, 20 kV source at 1.055 p.u."},
        {"id": "n1_high_demand", "simbench_case": "n1", "label": "High load (n-1)", "load_scale": 1.0, "pv_scale": 0.0, "source_vm_pu": 0.965,
         "description": "SimBench case n1: the high-load case SimBench provides for n-1 studies (same factors as hL). "
                        "This radial grid has one transformer and no alternative supply, so no outage is simulated."},
        {"id": "high_wind", "simbench_case": "hW", "label": "High load, high wind", "load_scale": 1.0, "pv_scale": 0.8, "source_vm_pu": 0.965,
         "description": "SimBench case hW: every customer at its individual peak, PV at 80% of rating, 20 kV source at 0.965 p.u." + _NO_WIND},
        {"id": "high_demand_high_pv", "simbench_case": "hPV", "label": "High load, high PV", "load_scale": 1.0, "pv_scale": 0.95, "source_vm_pu": 0.965,
         "description": "SimBench case hPV: every customer at its individual peak, PV at 95% of rating, 20 kV source at 0.965 p.u."
                        " Wind at 85 % applies only to wind generators; this low-voltage grid has none."},
        {"id": "low_demand_high_wind", "simbench_case": "lW", "label": "Low load, high wind", "load_scale": 0.1, "q_load_scale": 0.122543, "pv_scale": 0.8, "source_vm_pu": 1.055,
         "description": "SimBench case lW: 10% load, PV at 80% of rating, 20 kV source at 1.055 p.u." + _NO_WIND}],
    # hL assumes all peaks coincide; the samples test 70, 80 and 90 % of that.
    "sweep": {"load_scale_min": 0.7, "load_scale_max": 0.9, "samples": 3},
    "limits": {"min_voltage_pu": 0.90, "max_voltage_pu": 1.10,
               "max_line_loading_percent": 100, "max_transformer_loading_percent": 100},
    "limits_note": "Voltage band of ±10 % as in EN 50160; a study setting, not an operator's planning rule.",
}


def study_profile(network_id):
    """Scenarios, default load samples and default limits used for batch checks on a network."""
    if is_simbench(network_id):
        return deepcopy(_VILLAGE_PROFILE)
    if is_upload(network_id):
        profile = deepcopy(_VILLAGE_PROFILE)
        for scenario in profile["scenarios"]:
            scenario.pop("source_vm_pu", None)
            scenario["description"] = ("Demand and solar multipliers are study assumptions. "
                                       "The source voltage is preserved from the import.")
        profile["limits_note"] += " The file's own operating limits, if any, are not read."
        return profile
    if network_id in NETWORK_IDS or network_id == REINFORCED_ID:
        return deepcopy(_FIVE_HOUSE_PROFILE)
    raise ValueError("Unsupported network identifier")


_SYNTHETIC = {}


def _synthetic(network_id):
    """Building with pandapower's create functions is slow; build once per model definition and hand out copies.

    Keyed on the definition itself, so a changed NETWORK_SPEC gives a new model (reproduction detects the drift)."""
    import json
    key = (network_id, json.dumps([NETWORK_SPEC, REINFORCED_LINE], sort_keys=True, default=str))
    if key not in _SYNTHETIC:
        net = _build_synthetic(REINFORCED_LINE if network_id == REINFORCED_ID else None)
        if network_id == REINFORCED_ID:
            net.name = REINFORCED_ID
        _SYNTHETIC[key] = net
    return deepcopy(_SYNTHETIC[key])


def build_network(network_id="five_house_v1"):
    """Fresh allowlisted model; never deserialize client-supplied Python objects."""
    if network_id in ("five_house_v1", REINFORCED_ID):
        return _synthetic(network_id)
    if is_simbench(network_id):
        return deepcopy(_snapshot(network_id))
    if is_upload(network_id):
        return deepcopy(_uploaded(network_id)["net"])
    if network_id != "four_bus_example_v1":
        raise ValueError("Unsupported network identifier")
    from pandapower.networks import simple_four_bus_system
    net = simple_four_bus_system()
    # Stable UI IDs only: electrical parameters are preserved from the factory.
    for i in net.bus.index:
        net.bus.at[i, "name"] = f"benchmark_{i}"
    net.name = network_id
    return net


def connection_buses(network_id):
    if network_id in ("five_house_v1", REINFORCED_ID):
        return [f"house_{i}" for i in range(1, 6)]
    if network_id == "four_bus_example_v1":
        return ["benchmark_2", "benchmark_3"]
    if is_simbench(network_id):
        return [name for name in _snapshot(network_id).bus.name if str(name).startswith("home_")]
    if is_upload(network_id):
        return [name for name in _uploaded(network_id)["net"].bus.name if str(name).startswith("home_")]
    raise ValueError("Unsupported network identifier")


def model_fingerprint(net):
    """Hash actual model tables, including ratings, topology, scaling and taps."""
    import hashlib
    import json
    # pandas to_json handles null/NA deterministically, retaining table dtypes.
    tables = {name: net[name].to_json(orient="split", double_precision=15)
              for name in ("bus", "line", "trafo", "load", "sgen", "ext_grid", "switch")}
    payload = {"tables": tables, "frequency_hz": net.f_hz, "sn_mva": net.sn_mva}
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


_DETAILS = {}


def network_detail(network_id):
    """Cached for the SimBench networks, built from fixed snapshot files; the others are described afresh."""
    if not is_simbench(network_id):
        return _network_detail(network_id)
    if network_id not in _DETAILS:
        _DETAILS[network_id] = _network_detail(network_id)
    return deepcopy(_DETAILS[network_id])


def _network_detail(network_id):
    net = build_network(network_id)
    supported = connection_buses(network_id)
    buses = [{"id": str(row["name"]), "vn_kv": float(row.vn_kv),
              "connectable": str(row["name"]) in supported} for _, row in net.bus.iterrows()]
    edges = []
    for table, a, b, kind in ((net.line, "from_bus", "to_bus", "line"),
                              (net.trafo, "hv_bus", "lv_bus", "transformer")):
        for _, row in table.iterrows():
            edges.append({"id": str(row["name"]), "from": str(net.bus.at[row[a], "name"]),
                          "to": str(net.bus.at[row[b], "name"]), "kind": kind})
    if is_upload(network_id):
        meta = _uploaded(network_id)["meta"]
        return {"id": network_id, "name": meta["name"], "description": meta["description"],
                "source": meta["source"], "source_url": None, "license": "Your own data; not published by this tool",
                "model_hash": model_fingerprint(net), "buses": buses, "edges": edges,
                "connection_buses": supported, "bus_count": len(buses), "line_count": len(net.line),
                "transformer_count": len(net.trafo), "layout": meta["layout"],
                "source_ids": meta.get("source_ids", {}), "source_sha256": meta.get("source_sha256")}
    if is_simbench(network_id):
        meta = snapshot_meta(network_id)
        return {"id": network_id, "name": SIMBENCH[network_id]["name"],
                "description": "Public German low-voltage benchmark network; realistic structure, not an operator network.",
                "source": f"SimBench {meta['source_code']} (simbench {meta['simbench_version']}), repackaged",
                "source_url": "https://simbench.de/en/", "license": "ODbL 1.0 (database); see THIRD_PARTY_NOTICES.md",
                "model_hash": model_fingerprint(net), "buses": buses, "edges": edges,
                "connection_buses": supported, "bus_count": len(buses), "line_count": len(net.line),
                "transformer_count": len(net.trafo), "layout": "benchmark coordinates"}
    benchmark = network_id == "four_bus_example_v1"
    return {"id": network_id, "name": "Public four-bus example" if benchmark else "Synthetic five-house feeder" + (", reinforced cable" if network_id == REINFORCED_ID else ""),
            "description": "Small public reference circuit; not a realistic German utility feeder." if benchmark else "Illustrative five-house radial feeder; not operator data.",
            "source": "pandapower.networks.simple_four_bus_system (3.2.1)" if benchmark else "GRIDFORM synthetic fixture",
            "source_url": "https://github.com/e2nIEE/pandapower/blob/v3.2.1/pandapower/networks/simple_pandapower_test_networks.py" if benchmark else None,
            "license": "BSD-3-Clause (pandapower code); see THIRD_PARTY_NOTICES.md" if benchmark else "Project-authored synthetic data",
            "model_hash": model_fingerprint(net), "buses": buses, "edges": edges,
            "connection_buses": supported, "bus_count": len(buses), "line_count": len(net.line),
            "transformer_count": len(net.trafo), "layout": "schematic"}


def network_catalog():
    return [network_detail(network_id) for network_id in NETWORK_IDS]


def tree(net):
    """Parent bus, feeding line and distance from the LV busbar for every LV bus of a radial network."""
    lv = int(net.trafo.lv_bus.iloc[0])
    links = {}
    for index, row in net.line.iterrows():
        links.setdefault(int(row.from_bus), []).append((int(row.to_bus), index, float(row.length_km) * 1000))
        links.setdefault(int(row.to_bus), []).append((int(row.from_bus), index, float(row.length_km) * 1000))
    info, queue = {lv: {"parent": None, "line": None, "dist_m": 0.0, "feeder": None}}, [lv]
    while queue:
        bus = queue.pop(0)
        for other, line, length in sorted(links.get(bus, [])):
            if other not in info:
                feeder = info[bus]["feeder"] if info[bus]["feeder"] is not None else other
                info[other] = {"parent": bus, "line": line, "dist_m": info[bus]["dist_m"] + length, "feeder": feeder}
                queue.append(other)
    return lv, info


def path_lines(net, bus_name):
    """Line indices from the LV busbar to a named bus."""
    _, info = tree(net)
    bus = int(net.bus.index[net.bus.name == bus_name][0])
    lines = []
    while info[bus]["line"] is not None:
        lines.append(info[bus]["line"])
        bus = info[bus]["parent"]
    return lines[::-1]


def _coordinates(net, network_id):
    """Local metres east/north of the LV busbar. The five-house feeder gets a schematic straight street."""
    lv = int(net.trafo.lv_bus.iloc[0])
    if is_upload(network_id):
        xy = _uploaded(network_id)["meta"]["xy"]
        return {i: tuple(xy[str(net.bus.at[i, "name"])]) for i in net.bus.index}
    if not is_simbench(network_id):
        _, info = tree(net)
        return {i: ((info[i]["dist_m"], 0.0) if i in info else (-30.0, 0.0)) for i in net.bus.index}
    lonlat = {i: json.loads(g)["coordinates"] for i, g in net.bus.geo.items()}
    lon0, lat0 = lonlat[lv]
    return {i: ((lon - lon0) * 111320 * math.cos(math.radians(lat0)), (lat - lat0) * 110540)
            for i, (lon, lat) in lonlat.items()}


def device_kind(profile):
    """Device kind of a SimBench load profile name such as 'H0-A', 'HLS_A_11.0' or 'Air_Parallel_1'."""
    prefix = re.split(r"[-_]", str(profile))[0]
    return next((kind for code, kind in PROFILE_KINDS if code == prefix), "other")


DEVICE_KINDS = ("household", "ev", "heat_pump", "pv", "battery", "other")


def _devices(network_id, net):
    """Devices per bus index, from the SimBench load, PV and battery profiles. Empty for other networks."""
    out = {i: [] for i in net.bus.index}
    if not is_simbench(network_id):
        return out
    for row in net.load.itertuples():
        out[row.bus].append({"kind": device_kind(row.profile), "p_kw": round(float(row.p_mw) * 1000, 2),
                             "profile": str(row.profile), "source": "simbench"})
    pv_profile = day_profiles(network_id)["sgen_profile"]
    for row in net.sgen.itertuples():
        out[row.bus].append({"kind": "pv", "p_kw": round(float(row.p_mw) * 1000, 2),
                             "profile": pv_profile.get(str(row.name)), "source": "simbench"})
    index = {str(name): i for i, name in net.bus.name.items()}
    for battery in snapshot_meta(network_id).get("storage", []):
        out[index[battery["bus"]]].append({"kind": "battery", "p_kw": round(battery["p_kw"], 2), "e_kwh": round(battery["e_kwh"], 2),
                                           "profile": battery["profile"], "source": "simbench"})
    return out


def topology(network_id):
    if network_id.startswith("upload_"):
        return _topology(network_id)
    return _cached_topology(network_id)


@lru_cache(maxsize=8)
def _cached_topology(network_id):
    return _topology(network_id)


def _topology(network_id):
    """Everything a client needs to draw the network and to map result arrays back to equipment.

    `buses` and `lines` are in the same order as the result arrays of a batch check.
    """
    if network_id != "five_house_v1" and not is_simbench(network_id) and not is_upload(network_id):
        raise ValueError("Unsupported network identifier")
    net = build_network(network_id)
    lv, info = tree(net)
    xy = _coordinates(net, network_id)
    mv = int(net.trafo.hv_bus.iloc[0])
    load = net.load.groupby("bus").p_mw.sum() * 1000
    pv = net.sgen.groupby("bus").p_mw.sum() * 1000
    feeder_ids = sorted({v["feeder"] for v in info.values() if v["feeder"] is not None},
                        key=lambda b: str(net.bus.at[b, "name"]).rjust(12, "0"))
    feeder_no = {bus: n + 1 for n, bus in enumerate(feeder_ids)}
    connectable = set(connection_buses(network_id))
    devices = _devices(network_id, net)
    buses = []
    for i, row in net.bus.iterrows():
        name = str(row["name"])
        kind = "source" if i == mv else "station" if i == lv else "home" if name in connectable else "junction"
        node = info.get(i, {})
        buses.append({"id": name, "kind": kind, "x": round(xy[i][0], 1), "y": round(xy[i][1], 1),
                      "feeder": feeder_no.get(node.get("feeder")), "dist_m": round(node.get("dist_m", 0.0), 1),
                      "parent": None if node.get("parent") is None else str(net.bus.at[node["parent"], "name"]),
                      "load_kw": round(float(load.get(i, 0.0)), 2), "pv_kw": round(float(pv.get(i, 0.0)), 2),
                      "devices": devices[i]})
    lines = []
    for index, row in net.line.iterrows():
        child = int(row.to_bus) if info[int(row.to_bus)]["parent"] == int(row.from_bus) else int(row.from_bus)
        lines.append({"id": str(row["name"]), "from": str(net.bus.at[row.from_bus, "name"]),
                      "to": str(net.bus.at[row.to_bus, "name"]), "length_m": round(float(row.length_km) * 1000, 1),
                      "max_a": round(float(row.max_i_ka * row.df * row.parallel) * 1000, 1), "feeder": feeder_no[info[child]["feeder"]],
                      "r_ohm_per_km": float(row.r_ohm_per_km),
                      "cable": str(row.get("cable_type", "")) or None})
    trafo = net.trafo.iloc[0]
    has_tap = "tap_pos" in net.trafo and trafo.tap_pos == trafo.tap_pos
    feeders = []
    for bus, number in feeder_no.items():
        members = [b for b in buses if b["feeder"] == number]
        feeders.append({"id": number, "homes": sum(b["kind"] == "home" for b in members),
                        "length_m": round(sum(l["length_m"] for l in lines if l["feeder"] == number), 1),
                        "far_end_m": max(b["dist_m"] for b in members),
                        "load_kw": round(sum(b["load_kw"] for b in members), 1),
                        "pv_kw": round(sum(b["pv_kw"] for b in members), 1),
                        "first_line": str(net.line.at[info[bus]["line"], "name"])})
    detail = network_detail(network_id)
    report = snapshot_meta(network_id)["import_report"] if is_simbench(network_id) else _uploaded(network_id)["meta"]["report"] if is_upload(network_id) else [
        {"check": "Origin", "found": "Hand-written test feeder", "action": "No import; every value is in the source code."}]
    return {"id": network_id, "name": detail["name"], "description": detail["description"], "source": detail["source"],
            "source_url": detail["source_url"], "license": detail["license"], "model_hash": detail["model_hash"],
            "layout": detail["layout"], "buses": buses, "lines": lines, "feeders": feeders,
            "station": {"mv_bus": str(net.bus.at[mv, "name"]), "lv_bus": str(net.bus.at[lv, "name"]),
                        "sn_kva": round(float(trafo.sn_mva) * 1000, 1), "vk_percent": float(trafo.vk_percent),
                        "tap": {"pos": int(trafo.tap_pos), "min": int(trafo.tap_min), "max": int(trafo.tap_max),
                                "step_percent": float(trafo.tap_step_percent)} if has_tap else None},
            "totals": {"homes": len(connectable), "cable_m": round(sum(l["length_m"] for l in lines), 1),
                       "load_kw": round(float(net.load.p_mw.sum()) * 1000, 1),
                       "pv_kw": round(float(net.sgen.p_mw.sum()) * 1000, 1),
                       "pv_systems": int(len(net.sgen)),
                       # EV chargers and heat pumps are loads of a customer who is already counted
                       "customers": int(sum(d["kind"] not in ("ev", "heat_pump") for ds in devices.values() for d in ds if d["kind"] != "pv" and d["kind"] != "battery"))
                       if is_simbench(network_id) else int(len(net.load))},
            "device_counts": {kind: sum(d["kind"] == kind for ds in devices.values() for d in ds) for kind in DEVICE_KINDS}
            if is_simbench(network_id) else {},
            "scenario": snapshot_meta(network_id).get("scenario") if is_simbench(network_id) else None,
            "has_day_profiles": is_simbench(network_id),
            "data_report": report, "profile": study_profile(network_id)}
