"""Store the full SimBench year of quarter-hour factors for one packaged network.

    python scripts/build_year_profiles.py rural3
    python scripts/build_year_profiles.py urban6
    python scripts/build_year_profiles.py rural3 2   (SimBench scenario 2 = 2034)

Writes data/<stem>.year.npz: every load profile (p and q) and PV profile the network uses,
each stored once as uint16 codes with its own offset and step, the PV profile of every
existing solar system, and the start time. Factors multiply the rated values in the network file.
"""
import sys
import warnings
from pathlib import Path

import numpy as np
import pandapower as pp

KIND = sys.argv[1] if len(sys.argv) > 1 else "rural3"
SCENARIO = int(sys.argv[2]) if len(sys.argv) > 2 else 0      # 0 today, 1 = 2024, 2 = 2034
STEM = f"simbench_{KIND}" + ({1: "_2024", 2: "_2034"}.get(SCENARIO, ""))
DATA = Path(__file__).resolve().parents[1] / "src" / "gridform" / "data"
LEVELS = 65535


def main():
    warnings.filterwarnings("ignore")
    import simbench as sb
    src = sb.get_simbench_net(f"1-LV-{KIND}--{SCENARIO}-sw")
    net = pp.from_json_string((DATA / f"{STEM}.json").read_text())
    load_prof, pv_prof = src.profiles["load"], src.profiles["renewables"]
    if len(load_prof) % 96 or len(load_prof) != len(pv_prof):
        sys.exit("profiles are not whole quarter-hourly days")

    # Same matching as build_profiles.py: PV systems are found through their bus and rating.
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

    columns = {f"{name}_{part}": load_prof[f"{name}_{part}"] for name in sorted(set(net.load.profile)) for part in ("pload", "qload")}
    columns.update({name: pv_prof[name] for name in sorted(set(sgen_profile.values()))})
    values = np.array([c.to_numpy(dtype=float) for c in columns.values()])
    lo, hi = values.min(axis=1), values.max(axis=1)
    step = np.where(hi > lo, (hi - lo) / LEVELS, 1.0)
    codes = np.round((values - lo[:, None]) / step[:, None]).astype(np.uint16)
    error = np.abs(lo[:, None] + codes * step[:, None] - values).max()
    day, month, rest = str(load_prof["time"].iloc[0]).split(".")
    year, clock = rest.split(" ")
    out = DATA / f"{STEM}.year.npz"
    np.savez_compressed(out, names=np.array(list(columns)), codes=codes, lo=lo, step=step,
                        sgen_names=np.array(list(sgen_profile)), sgen_profiles=np.array(list(sgen_profile.values())),
                        start=np.array(f"{year}-{month}-{day}T{clock}"),
                        source=np.array(f"SimBench 1-LV-{KIND}--{SCENARIO}-sw year profiles (15-minute values)"))
    print(KIND, len(columns), "profiles,", codes.shape[1], "quarter-hours from", f"{year}-{month}-{day}", "largest rounding error",
          f"{error:.1e},", round(out.stat().st_size / 1e6, 2), "MB")


if __name__ == "__main__":
    main()
