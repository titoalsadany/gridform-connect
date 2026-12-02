"""The whole year in quarter-hours: how often, when and how badly a request would leave the limits.

A backward/forward sweep (the physics of validation.independent_sweep) screens every quarter-hour
of the SimBench year at once. pandapower then re-solves the quarter-hours that decide the answer:
those outside or close to a limit, the worst first, and a random sample as a check.
Load, solar, queue, measures, EV pattern and control follow the day simulation in timeseries.py.
"""
import warnings
from datetime import datetime, timedelta

import numpy as np
import pandapower as pp
from pandapower.powerflow import LoadflowNotConverged

from . import engine
from .models import ConnectionRequest, StudyLimits
from .network import build_network, connection_buses, study_profile, year_profiles
from .timeseries import DAY_FOR, DIM_KW, HOURS, MAX_PASSES, SOURCE_VM, STEPS as DAY, peak_start, source_voltage

GUARD_PU, GUARD_PERCENT = 0.005, 2.0              # "close to a limit" for the confirmation
CONFIRM_MAX, SAMPLE, SEED = 300, 20, 2016
POINTS, CHUNK, TOLERANCE, MAX_SWEEPS = 200, 4392, 1e-9, 100
KINDS = ("low_voltage", "high_voltage", "cable", "transformer")
FIELDS = ("v_min", "v_max", "line", "trafo", "v_min_at", "v_max_at", "line_at")
PICKS = (("v_min", np.nanargmin), ("v_max", np.nanargmax), ("line", np.nanargmax), ("trafo", np.nanargmax))
ASSUMPTIONS = [
    "Household demand and existing solar follow the SimBench year profiles, every quarter-hour of the year; the request is added on top. The demand factor multiplies every household, to test growth.",
    "Requests approved earlier in a queue are included, with the same daily pattern as the request.",
    "The 20 kV source voltage follows the same per-quarter-hour rule as the day simulation (see its assumptions): the high-demand value when the network without the request draws power from the 20 kV grid, the high-generation value when it feeds power back.",
    "An EV charger plugs in at the same time every day and runs at full power until the daily energy is delivered; charging stops at midnight. Unless a time is chosen, the plug-in time is the one the day simulation uses: on the demand peak of the highest-demand day. Requested solar follows the network's most common solar profile.",
    "Control works as in the day simulation: only in quarter-hours outside the limits, the charger is dimmed to 4.2 kW or the solar output is halved. This repeats until a pass finds nothing new, at most 8 passes.",
    "Every quarter-hour is screened with a fast sweep on the radial network: series impedances only, constant power. pandapower re-solves up to 300 quarter-hours: first any the sweep could not settle, then those outside or close to a limit, the worst first; then 20 random ones as a check, and the quarter-hour holding each worst value if it is not yet among them. All other numbers come from the screen. A quarter-hour the sweep could not settle and pandapower did not re-solve is left out of the counts and curves and reported.",
    "Balanced three-phase power flow per quarter-hour; no phase imbalance and no events shorter than 15 minutes.",
]


class YearStudy:
    """The network over one year. `screen` sweeps any set of quarter-hours; `solve` runs pandapower on a few."""

    def __init__(self, network_id, bus_id, limits, demand_scale=1.0, existing=(), ev_energy_kwh=30.0, start=72, measures=()):
        year = year_profiles(network_id)
        if year is None:
            raise ValueError("This network has no year profiles; the year simulation needs a packaged SimBench network.")
        self.limits, self.steps, self.days = limits, year["steps"], year["steps"] // DAY
        self.first = datetime.fromisoformat(year["start"])
        self.source_text = year["source"]
        prof = year["profiles"]
        self.net = net = build_network(network_id)
        engine.apply_measures(net, measures)
        engine.preflight(net)
        load, sgen = net.load, net.sgen
        self.household = len(load)
        self.load_p = np.array([prof[f"{name}_pload"] for name in load.profile]) * (load.p_mw.to_numpy() * demand_scale)[:, None]
        self.load_q = np.array([prof[f"{name}_qload"] for name in load.profile]) * (load.q_mvar.to_numpy() * demand_scale)[:, None]
        names = [year["sgen_profile"][str(name)] for name in sgen.name]
        self.sgen_p = np.array([prof[name] for name in names]).reshape(len(names), self.steps) * sgen.p_mw.to_numpy()[:, None]
        counts = {}
        for name in names:
            counts[name] = counts.get(name, 0) + 1
        self.pv_shape = prof[max(sorted(counts), key=counts.get)]
        self.start, self.energy = start, ev_energy_kwh
        self.fixed = []
        for number, device in enumerate(existing, start=1):
            bus = int(net.bus.index[net.bus.name == device.bus_id][0])
            index = pp.create_load(net, bus, p_mw=0, q_mvar=0, name=f"approved_{number}")
            curve = ev_year(device.p_kw, ev_energy_kwh, start, self.days)[0] if device.kind == "ev" else -device.p_kw * self.pv_shape
            self.fixed.append((index, bus, curve / 1000))
        self.bus = int(net.bus.index[net.bus.name == bus_id][0])
        self.device = pp.create_load(net, self.bus, p_mw=0, q_mvar=0, name="connection_request")
        self.settings = {**engine.solver_settings(net), "tolerance_mva": 1e-8}
        self._tree()
        position = {bus: k for k, bus in enumerate(self.order)}
        rows = lambda buses: np.array([position[b] for b in buses])
        self.load_row, self.sgen_row, self.device_row = rows(load.bus[:self.household]), rows(sgen.bus), position[self.bus]
        self.fixed_row = [position[bus] for _, bus, _ in self.fixed]
        net_p = self.load_p.sum(axis=0) - self.sgen_p.sum(axis=0) + sum((c for _, _, c in self.fixed), np.zeros(self.steps))
        self.source_vm = source_voltage(net_p)
        self.runs = self.sweeps = 0

    def _tree(self):
        """Radial order from the transformer, per-unit series impedances (1 MVA base) and current scales."""
        net, trafo = self.net, self.net.trafo.iloc[0]
        self.hv, lv = int(trafo.hv_bus), int(trafo.lv_bus)
        z_k, r_k = trafo.vk_percent / 100 / trafo.sn_mva, trafo.vkr_percent / 100 / trafo.sn_mva
        tap = 1.0
        if "tap_pos" in net.trafo and trafo.tap_pos == trafo.tap_pos:
            tap = 1 + (trafo.tap_pos - trafo.tap_neutral) * trafo.tap_step_percent / 100
        vn = net.bus.vn_kv
        self.ratio = 1 / tap * trafo.vn_lv_kv / vn[lv] * vn[self.hv] / trafo.vn_hv_kv
        self.trafo_scale = 100 * trafo.vn_lv_kv / vn[lv] / trafo.sn_mva / trafo.parallel / trafo.df
        links = {}
        for row in net.line.itertuples():
            z = complex(row.r_ohm_per_km, row.x_ohm_per_km) * row.length_km / row.parallel / vn[row.from_bus] ** 2
            scale = 100 / (np.sqrt(3) * vn[row.from_bus]) / (row.max_i_ka * row.df * row.parallel)
            for a, b in ((row.from_bus, row.to_bus), (row.to_bus, row.from_bus)):
                links.setdefault(a, []).append((b, z, row.Index, scale))
        order, parent, z, line, scale, seen = [lv], [-1], [complex(r_k, (z_k ** 2 - r_k ** 2) ** 0.5)], [-1], [0.0], {lv}
        for k in range(len(net.bus)):
            if k == len(order):
                break
            for other, impedance, index, s in links.get(order[k], []):
                if other not in seen:
                    seen.add(other)
                    order.append(other), parent.append(k), z.append(impedance), line.append(index), scale.append(s)
        if len(order) != len(net.bus) - 1 or len(net.line) != len(order) - 1:
            raise ValueError("The year screen needs a radial network with one transformer.")
        self.order, self.parent, self.z = np.array(order), np.array(parent), np.array(z)
        self.line_of, self.line_scale = np.array(line), np.array(scale)

    def injections(self, device_kw, steps):
        """Bus powers in MW/MVAr, rows in radial order, for the chosen quarter-hours."""
        p, q = np.zeros((len(self.order), len(steps))), np.zeros((len(self.order), len(steps)))
        np.add.at(p, self.load_row, self.load_p[:, steps])
        np.add.at(q, self.load_row, self.load_q[:, steps])
        np.add.at(p, self.sgen_row, -self.sgen_p[:, steps])
        for row, (_, _, curve) in zip(self.fixed_row, self.fixed):
            p[row] += curve[steps]
        p[self.device_row] += device_kw[steps] / 1000
        return p + 1j * q

    def sweep(self, device_kw, steps):
        """Voltages (radial order × steps) and branch currents in per unit, and per step whether the sweep settled."""
        s, source = self.injections(device_kw, steps), self.source_vm[steps] * self.ratio
        v, z, parent = np.tile(source.astype(complex), (len(self.order), 1)), self.z, self.parent
        settled = np.zeros(len(steps), dtype=bool)
        with np.errstate(all="ignore"):
            for _ in range(MAX_SWEEPS):
                i = np.conj(s / v)
                for k in range(len(self.order) - 1, 0, -1):
                    i[parent[k]] += i[k]
                new = np.empty_like(v)
                new[0] = source - z[0] * i[0]
                for k in range(1, len(self.order)):
                    new[k] = new[parent[k]] - z[k] * i[k]
                change, v = np.abs(new - v).max(axis=0), new
                settled = np.isfinite(change) & (change < TOLERANCE)
                if settled.all():
                    break
        self.sweeps += 1
        return v, i, settled & np.isfinite(v).all(axis=0) & np.isfinite(i).all(axis=0)

    def screen(self, device_kw, steps=None):
        """Lowest and highest voltage, highest cable and transformer loading per quarter-hour, with the element."""
        steps = np.arange(self.steps) if steps is None else np.asarray(steps)
        out = {k: np.zeros(len(steps)) for k in ("v_min", "v_max", "line", "trafo")}
        out.update({k: np.zeros(len(steps), dtype=int) for k in ("v_min_at", "v_max_at", "line_at")})
        out["converged"] = np.zeros(len(steps), dtype=bool)
        for a in range(0, len(steps), CHUNK):
            part = slice(a, a + CHUNK)
            v, i, out["converged"][part] = self.sweep(device_kw, steps[part])
            vm, ext = np.abs(v), self.source_vm[steps[part]]
            low, high = vm.argmin(axis=0), vm.argmax(axis=0)
            cols = np.arange(vm.shape[1])
            out["v_min"][part] = np.minimum(vm[low, cols], ext)
            out["v_max"][part] = np.maximum(vm[high, cols], ext)
            out["v_min_at"][part] = np.where(vm[low, cols] <= ext, self.order[low], self.hv)
            out["v_max_at"][part] = np.where(vm[high, cols] >= ext, self.order[high], self.hv)
            loading = np.abs(i[1:]) * self.line_scale[1:, None]
            worst = loading.argmax(axis=0)
            out["line"][part], out["line_at"][part] = loading[worst, cols], self.line_of[1:][worst]
            out["trafo"][part] = np.abs(i[0]) * self.trafo_scale
        return out

    def solve(self, device_kw, steps):
        """pandapower on the chosen quarter-hours, the same way DayStudy.run solves a day."""
        net, out = self.net, {k: [] for k in ("v_min", "v_max", "line", "trafo", "v_min_at", "v_max_at", "line_at", "vm")}
        households = net.load.index[:self.household]
        for t in steps:
            net.load.loc[households, "p_mw"] = self.load_p[:, t]
            net.load.loc[households, "q_mvar"] = self.load_q[:, t]
            for index, _, curve in self.fixed:
                net.load.at[index, "p_mw"] = curve[t]
            net.sgen["p_mw"] = self.sgen_p[:, t]
            net.load.at[self.device, "p_mw"] = device_kw[t] / 1000
            net.ext_grid["vm_pu"] = self.source_vm[t]
            try:
                pp.runpp(net, **self.settings)
            except LoadflowNotConverged as exc:
                raise ValueError(f"The power flow did not converge at {self.when(t)}.") from exc
            self.runs += 1
            vm, line = net.res_bus.vm_pu, net.res_line.loading_percent
            out["v_min"].append(vm.min()), out["v_max"].append(vm.max()), out["line"].append(line.max())
            out["v_min_at"].append(vm.idxmin()), out["v_max_at"].append(vm.idxmax()), out["line_at"].append(line.idxmax())
            out["trafo"].append(net.res_trafo.loading_percent.max()), out["vm"].append(vm.loc[self.order].to_numpy())
        return {k: np.array(v) for k, v in out.items()}

    def margin(self, r):
        """Distance to the nearest limit in guard bands: below 0 is outside, below 1 is close."""
        lim = self.limits
        return np.minimum.reduce([(r["v_min"] - lim.min_voltage_pu) / GUARD_PU, (lim.max_voltage_pu - r["v_max"]) / GUARD_PU,
                                  (lim.max_line_loading_percent - r["line"]) / GUARD_PERCENT,
                                  (lim.max_transformer_loading_percent - r["trafo"]) / GUARD_PERCENT])

    def outside(self, r):
        lim = self.limits
        return {"low_voltage": r["v_min"] < lim.min_voltage_pu, "high_voltage": r["v_max"] > lim.max_voltage_pu,
                "cable": r["line"] > lim.max_line_loading_percent, "transformer": r["trafo"] > lim.max_transformer_loading_percent}

    def when(self, step):
        return (self.first + timedelta(minutes=15 * int(step))).strftime("%Y-%m-%d %H:%M")


def ev_year(p_kw, energy_kwh, start_step, days, cap=None):
    """timeseries.ev_curve for every day at once; cap is (days × 96). Returns the year curve and the energy left per day."""
    curve, left = np.zeros((days, DAY)), np.full(days, float(energy_kwh))
    for t in range(start_step, DAY):
        limit = p_kw if cap is None else np.minimum(p_kw, cap[:, t])
        power = np.where(left > 1e-9, np.minimum(limit, left / HOURS), 0.0)
        curve[:, t], left = power, left - power * HOURS
    return curve.ravel(), np.maximum(left, 0.0)


def _downsample(values, descending):
    values = values[np.isfinite(values)]
    ordered = np.sort(values)[::-1] if descending else np.sort(values)
    return ordered[np.linspace(0, len(ordered) - 1, POINTS).round().astype(int)]


def _confirm(study, scenarios, rng):
    """Re-solve the quarter-hours that matter with pandapower and put its values into the scenarios."""
    keys = list(scenarios)
    owner = {keys[0]: np.zeros(study.steps, dtype=int)}           # which scenario's power flow a quarter-hour shares
    for n, key in enumerate(keys[1:], start=1):
        same = np.abs(scenarios[key]["device"] - scenarios[keys[n - 1]]["device"]) < 1e-12
        owner[key] = np.where(same, owner[keys[n - 1]], n)
    # Quarter-hours the sweep did not settle come first, the worst last iterate first (non-finite ones before all).
    unsettled, margins, forced = {}, {}, []
    for n, key in enumerate(keys):
        r = scenarios[key]["screen"]
        mine, settled, margin = owner[key] == n, r["converged"], study.margin(r)
        for t in np.flatnonzero(mine & ~settled):
            unsettled[(n, int(t))] = float(margin[t]) if np.isfinite(margin[t]) else -np.inf
        for t in np.flatnonzero(mine & settled & (margin < 1)):
            margins[(n, int(t))] = float(margin[t])
        if settled.any():
            for k, pick in PICKS:
                t = int(pick(np.where(settled, r[k], np.nan)))
                forced.append((int(owner[key][t]), t))
    chosen = list(dict.fromkeys(sorted(unsettled, key=unsettled.get) + forced + sorted(margins, key=margins.get)))[:CONFIRM_MAX]
    states = [(n, t) for n in range(len(keys)) for t in np.flatnonzero(owner[keys[n]] == n)]
    pool = [s for s in (states[i] for i in rng.choice(len(states), size=min(len(states), 4 * SAMPLE), replace=False)) if s not in set(chosen)]
    sample = [(int(n), int(t)) for n, t in pool[:SAMPLE]]
    worst_v = worst_load = 0.0
    reclassified, merged = 0, {key: {k: s["screen"][k].copy() for k in FIELDS} for key, s in scenarios.items()}

    def put(n, steps, exact):
        for other in keys:
            shared = owner[other][steps] == n
            for k in FIELDS:
                merged[other][k][steps[shared]] = exact[k][shared]

    for n, key in enumerate(keys):
        steps = np.array(sorted(t for m, t in chosen + sample if m == n), dtype=int)
        if not len(steps):
            continue
        exact, device = study.solve(scenarios[key]["device"], steps), scenarios[key]["device"]
        v, _, settled = study.sweep(device, steps)
        if settled.any():          # the screen's accuracy, measured where the screen settled
            worst_v = max(worst_v, float(np.abs(np.abs(v[:, settled]) - exact["vm"].T[:, settled]).max()))
            quick = {k: x[steps][settled] for k, x in scenarios[key]["screen"].items()}
            check = {k: x[settled] for k, x in exact.items()}
            worst_load = max(worst_load, float(np.abs(quick["line"] - check["line"]).max()), float(np.abs(quick["trafo"] - check["trafo"]).max()))
            reclassified += int(((study.margin(quick) < 0) != (study.margin(check) < 0)).sum())
        put(n, steps, exact)
    confirmed = np.zeros((len(keys), study.steps), dtype=bool)
    for n, t in chosen + sample:
        confirmed[n, t] = True
    unresolved = {}
    for key in keys:
        unresolved[key] = ~scenarios[key]["screen"]["converged"] & ~confirmed[owner[key], np.arange(study.steps)]
        for k in ("v_min", "v_max", "line", "trafo"):
            merged[key][k][unresolved[key]] = np.nan
    # The quarter-hour holding each worst value is re-solved if it was only screened, so every worst value is pandapower's.
    rechecked = 0
    for key in keys:
        for k, pick in PICKS:
            while True:
                t = int(pick(merged[key][k]))
                n = int(owner[key][t])
                if confirmed[n, t]:
                    break
                put(n, np.array([t]), study.solve(scenarios[keys[n]]["device"], np.array([t])))
                confirmed[n, t], rechecked = True, rechecked + 1
    for n, key in enumerate(keys):
        scenarios[key]["result"], scenarios[key]["confirmed"] = merged[key], confirmed[owner[key], np.arange(study.steps)]
        scenarios[key]["unresolved"] = unresolved[key]
    left = sum(1 for n, t in unsettled if not confirmed[n, t])
    return {"power_flows": len(chosen) + len(sample) + rechecked, "worst_and_close": len(chosen), "sample": len(sample),
            "worst_rechecked": rechecked, "close_or_outside": len(margins),
            "left_to_the_screen": max(len(margins) - len(set(chosen) & set(margins)), 0),
            "largest_voltage_difference_pu": float(f"{worst_v:.2g}"), "largest_loading_difference_percent": round(worst_load, 2),
            "reclassified": reclassified, "screen_not_converged": len(unsettled), "not_converged": left,
            "not_converged_text": (f"In {left} quarter-hours the fast screen did not settle and pandapower did not re-solve them. "
                                   "They are left out of the counts, curves and worst values, so the year may be worse than shown.")
                                  if left else "The fast screen settled in every quarter-hour or pandapower re-solved it.",
            "note": "Worst values are pandapower results: the quarter-hour holding each worst value is always re-solved. "
                    "Counts, curves and daily values use pandapower for the confirmed quarter-hours and the screen for all others."}


def _summary(study, scenario, months, wanted_kwh):
    r, confirmed, device, unresolved = scenario["result"], scenario["confirmed"], scenario["device"], scenario["unresolved"]
    outside = study.outside(r)
    bad = np.logical_or.reduce(list(outside.values()))
    names = {"bus": study.net.bus.name, "line": study.net.line.name}
    worst = {}
    for kind, (key, pick, at, table) in zip(KINDS, (("v_min", np.nanargmin, "v_min_at", "bus"), ("v_max", np.nanargmax, "v_max_at", "bus"),
                                                     ("line", np.nanargmax, "line_at", "line"), ("trafo", np.nanargmax, None, None))):
        t = int(pick(r[key]))
        worst[kind] = {"quarter_hours": int(outside[kind].sum()), "hours": round(float(outside[kind].sum()) * HOURS, 2),
                       "worst": round(float(r[key][t]), 4 if key.startswith("v") else 1), "at": study.when(t),
                       "element": str(names[table][int(r[at][t])]) if at else "transformer_1", "confirmed": bool(confirmed[t])}
    delivered = float(np.abs(device).sum() * HOURS)
    missing = max(wanted_kwh - delivered, 0.0)
    return {"quarter_hours_outside": int(bad.sum()), "hours_outside": round(float(bad.sum()) * HOURS, 2),
            "days_affected": int(bad.reshape(study.days, DAY).any(axis=1).sum()),
            "monthly_quarter_hours": np.bincount(months[bad], minlength=12).tolist(), "by_kind": worst,
            "energy_kwh": round(delivered, 1), "energy_wanted_kwh": round(wanted_kwh, 1), "energy_missing_kwh": round(missing, 1),
            "energy_missing_percent": round(100 * missing / wanted_kwh, 2) if wanted_kwh else 0.0,
            "quarter_hours_not_converged": int(unresolved.sum()), "fits": not bool(bad.any() or unresolved.any())}, bad


def _pack(study, key, title, scenario, months, wanted_kwh):
    summary, bad = _summary(study, scenario, months, wanted_kwh)
    r = scenario["result"]
    def daily(x, f, digits):          # None for a day with no settled value
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            values = f(x.reshape(study.days, DAY), axis=1)
        return [round(float(v), digits) if np.isfinite(v) else None for v in values]

    return {"key": key, "title": title, "summary": summary,
            "duration": {"v_min": [round(float(v), 4) for v in _downsample(r["v_min"], False)],
                         "v_max": [round(float(v), 4) for v in _downsample(r["v_max"], True)],
                         "trafo": [round(float(v), 1) for v in _downsample(r["trafo"], True)]},
            "daily": {"v_min": daily(r["v_min"], np.nanmin, 4), "v_max": daily(r["v_max"], np.nanmax, 4),
                      "line": daily(r["line"], np.nanmax, 1), "trafo": daily(r["trafo"], np.nanmax, 1)}}, bad


def simulate_year(network_id, request: ConnectionRequest, control=True, demand_scale=1.0, ev_energy_kwh=30.0, ev_start_hour=None,
                  existing=(), measures=(), limits=None):
    """Today, the request as asked and the request under automatic control, over every quarter-hour of the year."""
    buses = set(connection_buses(network_id))
    if request.bus_id not in buses or any(d.bus_id not in buses for d in existing):
        raise ValueError("Connection bus is not supported by the selected network")
    if not (1 <= ev_energy_kwh <= 150 and (ev_start_hour is None or 0 <= ev_start_hour <= 23) and 0.5 <= demand_scale <= 3):
        raise ValueError("Daily EV energy 1–150 kWh, plug-in hour 0–23, demand factor 0.5–3.")
    if year_profiles(network_id) is None:
        raise ValueError("This network has no year profiles; the year simulation needs a packaged SimBench network.")
    limits = limits or StudyLimits(**study_profile(network_id)["limits"])
    ev = request.kind == "ev"
    start = peak_start(network_id, DAY_FOR["ev"], request.p_kw, ev_energy_kwh) if ev_start_hour is None else int(round(ev_start_hour * 4))
    study = YearStudy(network_id, request.bus_id, limits, demand_scale, existing, ev_energy_kwh, start, measures)
    device = ev_year(request.p_kw, ev_energy_kwh, start, study.days)[0] if ev else -request.p_kw * study.pv_shape
    wanted = float(np.abs(device).sum() * HOURS)
    zero = np.zeros(study.steps)
    scenarios = {"today": {"device": zero, "screen": study.screen(zero)}, "request": {"device": device, "screen": study.screen(device)}}

    passes, why = [], []
    if control:
        # Closed loop as in the day simulation: reduce the device only where the last pass found a problem.
        cap = np.full(study.steps, float(request.p_kw))
        undimmable = ev and request.p_kw <= DIM_KW + 1e-9
        curve, result = device.copy(), scenarios["request"]["screen"]
        for number in range(1, MAX_PASSES + 1):
            outside = study.margin(result) < 0
            bad = outside & (np.abs(curve) > 1e-9)
            now = bad & (cap > DIM_KW + 1e-9) if ev else bad      # a charger at or below 4.2 kW cannot be dimmed
            passes.append({"pass": number, "quarter_hours_outside": int(outside.sum()), "reduced_now": int(now.sum()),
                           "action": "none needed" if not bad.any() else ("dim the charger to 4.2 kW in those quarter-hours" if ev
                                     else "curtail the solar output in those quarter-hours")})
            if not bad.any():
                break
            if ev:
                if not now.any():
                    passes[-1]["action"] = (f"the charger draws {request.p_kw:g} kW, at or below 4.2 kW, so it cannot be dimmed"
                                            if undimmable else "already at 4.2 kW; dimming alone is not enough")
                    break
                cap[now] = DIM_KW
                curve = ev_year(request.p_kw, ev_energy_kwh, start, study.days, cap.reshape(study.days, DAY))[0]
            else:
                cap[bad] = np.minimum(cap[bad], np.abs(curve[bad])) * 0.5
                curve = -np.minimum(request.p_kw * study.pv_shape, cap)
            result = study.screen(curve)
        scenarios["controlled"] = {"device": curve, "screen": result}

    confirmed = _confirm(study, scenarios, np.random.default_rng(SEED))
    months = np.array([(study.first + timedelta(days=d)).month - 1 for d in range(study.days)]).repeat(DAY)
    titles = {"today": "Today, without the request", "request": "With the request, uncontrolled",
              "controlled": "With automatic dimming (§14a)" if ev else "With automatic curtailment"}
    packed, bad = [], {}
    for key, scenario in scenarios.items():
        item, bad[key] = _pack(study, key, titles[key], scenario, months, 0.0 if key == "today" else wanted)
        packed.append(item)
    if control:
        summary = packed[-1]["summary"]
        # A quarter-hour counts as reduced only where control set the device below the requested power.
        reduced = cap < request.p_kw - 1e-9
        at_minimum = cap <= DIM_KW + 1e-9 if ev else reduced         # control cannot go lower there
        reduction = ("dimmed to 4.2 kW" if not undimmable else f"none: the charger draws {request.p_kw:g} kW, at or below the 4.2 kW "
                     "a dimmed charger keeps (§14a EnWG), so control cannot reduce it") if ev else "solar output curtailed"
        summary.update({"quarter_hours_reduced": int(reduced.sum()), "reduction": reduction,
                        "caused_by_request": int((bad["request"] & ~bad["today"]).sum())})
        minimum_text = ("Still outside with the charger dimmed to 4.2 kW." if not undimmable else
                        f"Still outside with the charger at its full {request.p_kw:g} kW; a charger at or below 4.2 kW cannot be dimmed.") \
            if ev else "Still outside with the solar output curtailed."
        # Every quarter-hour still outside falls into exactly one of these.
        left, seen = bad["controlled"] & ~bad["today"], study.margin(scenarios["controlled"]["screen"]) < 0
        for reason, mask, text in (
                ("outside_without_request", bad["controlled"] & bad["today"], "Outside the limits without the request too. Controlling this device cannot remove them."),
                ("outside_at_minimum", left & at_minimum, minimum_text),
                ("outside_only_in_check", left & ~at_minimum & ~seen, "Outside only in the pandapower check, so control did not act there."),
                ("pass_limit", left & ~at_minimum & seen, f"Control stopped after {len(passes)} passes before it reached these.")):
            if mask.any():
                why.append({"reason": reason, "quarter_hours": int(mask.sum()), "text": text})
        summary["still_outside_because"] = why
        packed[-1]["passes"] = passes

    return {"network": network_id, "request": {"kind": request.kind, "bus": request.bus_id, "p": request.p_kw},
            "year": {"start": study.when(0)[:10], "end": study.when(study.steps - 1)[:10], "days": study.days,
                     "quarter_hours": study.steps, "source": study.source_text, "source_vm_pu": SOURCE_VM,
                     "quarter_hours_importing": int((study.source_vm == SOURCE_VM["import"]).sum()), "demand_scale": demand_scale},
            "existing": len(existing), "measures": [m.model_dump(mode="json") for m in measures],
            "ev": {"energy_kwh": ev_energy_kwh, "start": f"{start // 4:02d}:{start % 4 * 15:02d}",
                   "start_rule": "on the demand peak of the highest-demand day" if ev_start_hour is None else "chosen"} if ev else None,
            "limits": limits.model_dump(), "scenarios": packed, "confirmed": confirmed,
            "duration_hours": [round(float(h), 1) for h in np.linspace(0, study.steps - 1, POINTS).round() * HOURS],
            "screen_sweeps": study.sweeps, "power_flows": study.runs, "assumptions": ASSUMPTIONS,
            "verdict_label": "Engineering review required; no connection approval."}
