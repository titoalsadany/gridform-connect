"""Build a packaged network from a SimBench low-voltage benchmark.

    python scripts/build_simbench_snapshot.py                 -> the rural village (1-LV-rural3--0-sw)
    python scripts/build_simbench_snapshot.py urban6          -> the urban district (1-LV-urban6--0-sw)
    python scripts/build_simbench_snapshot.py rural3 2        -> the village in SimBench's 2034 scenario (1-LV-rural3--2-sw)

The second argument is the SimBench scenario: 0 = today (stem simbench_<grid>), 1 = 2024,
2 = 2034 (stem simbench_<grid>_<year>). Future scenarios keep the same lines and buses and add
EV chargers, heat pumps, PV and home batteries.

Run once by a maintainer (needs `simbench==1.6.1`); the app itself only reads the
resulting JSON, so SimBench is not a runtime dependency.

Every change made to the benchmark data is listed in the sidecar report so the
"Grid data" view can show it. Electrical parameters are copied unchanged.
"""
import json
import math
import sys
import warnings
from pathlib import Path

import pandapower as pp
import pandapower.topology as top

KIND = sys.argv[1] if len(sys.argv) > 1 else "rural3"
if KIND not in ("rural3", "urban6", "semiurb4"):
    sys.exit("unknown benchmark")
SCENARIO = int(sys.argv[2]) if len(sys.argv) > 2 else 0
YEARS = {0: 2016, 1: 2024, 2: 2034}              # SimBench scenario -> year it stands for (0: data year of today's grid)
if SCENARIO not in YEARS:
    sys.exit("unknown scenario")
SOURCE_CODE = f"1-LV-{KIND}--{SCENARIO}-sw"
STEM = f"simbench_{KIND}" + (f"_{YEARS[SCENARIO]}" if SCENARIO else "")
OUT = Path(__file__).resolve().parents[1] / "src" / "gridform" / "data"


def main():
    warnings.filterwarnings("ignore")
    import simbench as sb
    src = sb.get_simbench_net(SOURCE_CODE)
    report = []

    zip_cols = ["const_z_p_percent", "const_i_p_percent", "const_z_q_percent", "const_i_q_percent"]
    missing_zip = int(src.load[zip_cols].isna().any(axis=1).sum())
    report.append({"check": "Load voltage-dependence columns", "found": f"{missing_zip} loads without values",
                   "action": "Treated as constant-power loads (0 % constant impedance / current)."})
    if not src.switch.closed.all():
        sys.exit("unexpected open switch in benchmark")
    report.append({"check": "Switches", "found": f"{len(src.switch)} switches, all closed",
                   "action": "Removed; a closed switch does not change the calculation."})
    report.append({"check": "Line routes", "found": f"{int(src.line.geo.isna().sum())} of {len(src.line)} lines without a drawn route",
                   "action": "Drawn as straight segments between their two end points."})
    report.append({"check": "Bus coordinates", "found": f"{int(src.bus.geo.notna().sum())} of {len(src.bus)} buses have coordinates",
                   "action": "Used as published."})

    if len(src.storage):
        report.append({"check": "Home batteries", "found": f"{len(src.storage)} PV home batteries ({src.storage.max_e_mwh.sum() * 1000:.0f} kWh)",
                       "action": "Kept as device data, not as load-flow elements: the study cases assume 0 kW from every battery."})

    trafo = src.trafo.iloc[0]
    mv, lv = int(trafo.hv_bus), int(trafo.lv_bus)
    graph = top.create_nxgraph(src, include_trafos=False)
    lonlat = {i: json.loads(g)["coordinates"] for i, g in src.bus.geo.items()}

    def bearing(bus):
        dx = (lonlat[bus][0] - lonlat[lv][0]) * math.cos(math.radians(lonlat[lv][1]))
        dy = lonlat[bus][1] - lonlat[lv][1]
        return math.atan2(dx, dy) % (2 * math.pi)

    load_buses = set(src.load.bus)
    names, homes, nodes = {mv: "station_mv", lv: "station_lv"}, 0, 0
    for first in sorted(graph.neighbors(lv), key=bearing):          # feeders clockwise from north
        order, seen, queue = [], {lv, first}, [first]
        while queue:                                               # breadth-first along the feeder
            bus = queue.pop(0)
            order.append(bus)
            for nxt in sorted(set(graph.neighbors(bus)) - seen):
                seen.add(nxt)
                queue.append(nxt)
        for bus in order:
            if bus in load_buses:
                homes += 1
                names[bus] = f"home_{homes}"
            else:
                nodes += 1
                names[bus] = f"node_{nodes}"
    if set(names) != set(src.bus.index):
        sys.exit("bus naming did not cover the network")

    net = pp.create_empty_network(name=f"{STEM}_v1", f_hz=50)
    new = {}
    for old in sorted(names, key=lambda b: (names[b].split("_")[0] != "station", names[b].split("_")[0], int(names[b].split("_")[1]) if names[b].split("_")[1].isdigit() else 0)):
        new[old] = pp.create_bus(net, vn_kv=float(src.bus.at[old, "vn_kv"]), name=names[old],
                                 geodata=tuple(lonlat[old]), source_name=str(src.bus.at[old, "name"]))
    pp.create_ext_grid(net, new[mv], vm_pu=1.0, name="external_grid")
    pp.create_transformer_from_parameters(
        net, new[mv], new[lv], name="transformer_1", sn_mva=float(trafo.sn_mva), vn_hv_kv=float(trafo.vn_hv_kv),
        vn_lv_kv=float(trafo.vn_lv_kv), vk_percent=float(trafo.vk_percent), vkr_percent=float(trafo.vkr_percent),
        pfe_kw=float(trafo.pfe_kw), i0_percent=float(trafo.i0_percent), shift_degree=float(trafo.shift_degree),
        tap_side=str(trafo.tap_side), tap_neutral=int(trafo.tap_neutral), tap_min=int(trafo.tap_min),
        tap_max=int(trafo.tap_max), tap_step_percent=float(trafo.tap_step_percent), tap_pos=int(trafo.tap_pos),
        tap_changer_type="Ratio", source_type=str(trafo.std_type))
    line_rows = sorted(src.line.itertuples(), key=lambda r: (min(names[r.from_bus], names[r.to_bus]), max(names[r.from_bus], names[r.to_bus])))
    for number, row in enumerate(line_rows, start=1):
        pp.create_line_from_parameters(
            net, new[row.from_bus], new[row.to_bus], length_km=float(row.length_km), name=f"line_{number}",
            r_ohm_per_km=float(row.r_ohm_per_km), x_ohm_per_km=float(row.x_ohm_per_km),
            c_nf_per_km=float(row.c_nf_per_km), max_i_ka=float(row.max_i_ka),
            source_name=str(row.name), cable_type=str(row.std_type))
    for number, row in enumerate(sorted(src.load.itertuples(), key=lambda r: int(names[r.bus].split("_")[1])), start=1):
        pp.create_load(net, new[row.bus], p_mw=float(row.p_mw), q_mvar=float(row.q_mvar), name=f"load_{number}",
                       profile=str(row.profile))
    for number, row in enumerate(sorted(src.sgen.itertuples(), key=lambda r: int(names[r.bus].split("_")[1])), start=1):
        pp.create_sgen(net, new[row.bus], p_mw=float(row.p_mw), q_mvar=float(row.q_mvar), name=f"existing_pv_{number}")

    pp.runpp(net, calculate_voltage_angles=True, init="dc")       # the copy must solve before it is shipped
    OUT.mkdir(exist_ok=True)
    (OUT / f"{STEM}.json").write_text(pp.to_json(net))
    load_cases = {case: {k: float(v) for k, v in row.items()} for case, row in src.loadcases.loc[["hL", "lPV"]].iterrows()}
    loadcases = {case: {k: float(v) for k, v in row.items()} for case, row in src.loadcases.iterrows()}
    storage = [{"bus": names[int(row.bus)], "p_kw": round(abs(float(row.p_mw)) * 1000, 4), "e_kwh": round(float(row.max_e_mwh) * 1000, 4),
                "profile": str(row.profile), "type": str(row.type)}
               for row in sorted(src.storage.itertuples(), key=lambda r: int(names[r.bus].split("_")[1]))]
    (OUT / f"{STEM}.meta.json").write_text(json.dumps({
        "source_code": SOURCE_CODE, "simbench_version": sb.__version__ if hasattr(sb, "__version__") else "1.6.1",
        "scenario": {"simbench": SCENARIO, "year": YEARS[SCENARIO]},
        "load_cases": load_cases, "loadcases": loadcases, "storage": storage, "import_report": report,
        "counts": {"buses": len(net.bus), "homes": homes, "customers": len(net.load), "junctions": nodes, "lines": len(net.line),
                   "loads": len(net.load), "existing_pv": len(net.sgen), "storage": len(storage)}}, indent=1))
    print(len(net.bus), "buses,", homes, "homes,", nodes, "junctions,", len(net.line), "lines ->", OUT)


if __name__ == "__main__":
    main()
