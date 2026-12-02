"""Pick two representative days from the SimBench year profiles and store them per network.

    python scripts/build_profiles.py rural3
    python scripts/build_profiles.py urban6
    python scripts/build_profiles.py rural3 2   (SimBench scenario 2 = 2034)

For each packaged network this writes data/<stem>.profiles.json with, for 96 quarter-hours:
the factor every load profile and every PV profile has on
  * the day with the highest total demand of the year ("winter"), and
  * the day with the highest surplus of solar over demand ("summer").
Factors multiply the rated values in the network file, exactly as SimBench defines them.
"""
import json
import sys
import warnings
from pathlib import Path

import numpy as np
import pandapower as pp

KIND = sys.argv[1] if len(sys.argv) > 1 else "rural3"
SCENARIO = int(sys.argv[2]) if len(sys.argv) > 2 else 0      # 0 today, 1 = 2024, 2 = 2034
STEM = f"simbench_{KIND}" + ({1: "_2024", 2: "_2034"}.get(SCENARIO, ""))
DATA = Path(__file__).resolve().parents[1] / "src" / "gridform" / "data"


def main():
    warnings.filterwarnings("ignore")
    import simbench as sb
    src = sb.get_simbench_net(f"1-LV-{KIND}--{SCENARIO}-sw")
    net = pp.from_json_string((DATA / f"{STEM}.json").read_text())
    load_prof, pv_prof = src.profiles["load"], src.profiles["renewables"]
    steps = len(load_prof)
    if steps % 96:
        sys.exit("profiles are not quarter-hourly")

    # The packaged file keeps each load's profile name; PV systems are matched through their bus.
    source_bus = {str(row.source_name): i for i, row in net.bus.iterrows()}
    remaining = {}
    for row in src.sgen.itertuples():
        remaining.setdefault(source_bus[str(src.bus.at[row.bus, "name"])], []).append((float(row.p_mw), str(row.profile)))
    sgen_profile = {}
    for row in net.sgen.itertuples():
        options = remaining[row.bus]
        match = next(o for o in options if abs(o[0] - float(row.p_mw)) < 1e-12)
        options.remove(match)
        sgen_profile[str(row.name)] = match[1]

    demand = np.zeros(steps)
    for row in net.load.itertuples():
        demand += float(row.p_mw) * load_prof[f"{row.profile}_pload"].to_numpy()
    solar = np.zeros(steps)
    for row in net.sgen.itertuples():
        solar += float(row.p_mw) * pv_prof[sgen_profile[str(row.name)]].to_numpy()
    days = steps // 96
    winter = int(demand.reshape(days, 96).max(axis=1).argmax())
    summer = int((solar - demand).reshape(days, 96).max(axis=1).argmax())

    def day(index, why):
        rows = slice(index * 96, index * 96 + 96)
        loads = sorted(set(net.load.profile))
        return {"date": str(load_prof["time"].iloc[index * 96]).split(" ")[0], "why": why,
                "load": {name: {"p": [round(float(v), 5) for v in load_prof[f"{name}_pload"].iloc[rows]],
                                "q": [round(float(v), 5) for v in load_prof[f"{name}_qload"].iloc[rows]]} for name in loads},
                "pv": {name: [round(float(v), 5) for v in pv_prof[name].iloc[rows]] for name in sorted(set(sgen_profile.values()))},
                "peak_demand_kw": round(float(demand[rows].max()) * 1000, 1),
                "peak_solar_kw": round(float(solar[rows].max()) * 1000, 1)}

    out = {"source": f"SimBench 1-LV-{KIND}--{SCENARIO}-sw year profiles (2016, 15-minute values)", "sgen_profile": sgen_profile,
           "days": {"winter": day(winter, "Day with the highest total demand of the year"),
                    "summer": day(summer, "Day with the highest surplus of solar over demand")}}
    (DATA / f"{STEM}.profiles.json").write_text(json.dumps(out, separators=(",", ":")))
    for key, value in out["days"].items():
        print(KIND, key, value["date"], "peak demand", value["peak_demand_kw"], "kW, peak solar", value["peak_solar_kw"], "kW")


if __name__ == "__main__":
    main()
