"""One day in quarter-hours: what a request does to the grid hour by hour, and what control or a battery changes.

The static check asks "does it fit in the worst case?". This module asks "when, and for how long,
would it not fit?" using the measured-style year profiles SimBench publishes with its networks.

Every scenario is a full set of 96 power flows. The controlled scenario is a closed loop:
simulate the day, find the quarter-hours outside the limits, reduce the device only there,
simulate again, and repeat until a pass finds nothing new.
"""
import math

import numpy as np
import pandapower as pp
from pandapower.powerflow import LoadflowNotConverged

from . import engine
from .models import ConnectionRequest, StudyLimits
from .network import build_network, connection_buses, day_profiles, study_profile

STEPS, HOURS = 96, 0.25
DIM_KW = 4.2                 # §14a EnWG: a dimmed charger keeps at least 4.2 kW
ONE_WAY_EFFICIENCY = 0.95    # battery charging and discharging, each
FEED_IN_SHARE = 0.6          # battery rule for solar: store what exceeds 60 % of the rated power
MAX_PASSES = 8
DAY_FOR = {"ev": "winter", "pv": "summer"}
SOURCE_VM = {"import": 0.965, "export": 1.055}   # the 20 kV source in the static worst cases (SimBench hL and lPV)
ASSUMPTIONS = [
    "Household demand and existing solar follow the SimBench profiles of the chosen day; the request is added on top. The demand factor multiplies every household, to test growth.",
    "Requests approved earlier in a queue are included: their chargers all start at the same plug-in time, which is the unfavourable case.",
    "The 20 kV source voltage is set for every quarter-hour from the network without the request: 0.965 p.u. (the high-demand worst case) when the network draws power from the 20 kV grid, 1.055 p.u. (the high-generation worst case) when it feeds power back. The day and the year simulations use the same rule.",
    "An EV charger runs at full power from the plug-in time until the daily energy is delivered. Unless a time is chosen, charging is placed on the day's demand peak, the unfavourable timing. Requested solar follows the network's most common solar profile.",
    "The battery follows a fixed rule, not an optimisation: for a charger it fills at night and supplies the charger; for solar it stores output above 60 % of the rated power and empties in the evening.",
    "Balanced three-phase power flow per quarter-hour; no phase imbalance and no events shorter than 15 minutes.",
]


def source_voltage(net_mw):
    """20 kV source voltage per quarter-hour. net_mw is the network's own exchange without the request
    (households plus approved requests minus existing solar): drawing power (>= 0) gives the high-demand
    value, feeding back gives the high-generation value. DayStudy and the year simulation both use this."""
    return np.where(np.asarray(net_mw) >= 0, SOURCE_VM["import"], SOURCE_VM["export"])


class DayStudy:
    """The network of one day; `run` returns the result arrays for one device power curve."""

    def __init__(self, network_id, day, bus_id, limits, demand_scale=1.0, existing=(), ev_energy_kwh=30.0, start=72, measures=()):
        profiles = day_profiles(network_id)
        if profiles is None:
            raise ValueError("This network has no time profiles; the day simulation needs a packaged SimBench network.")
        self.day, self.limits = profiles["days"][day], limits
        self.net = build_network(network_id)
        engine.apply_measures(self.net, measures)
        engine.preflight(self.net)
        self.bus = int(self.net.bus.index[self.net.bus.name == bus_id][0])
        self.bus_pos = list(self.net.bus.index).index(self.bus)
        load, sgen = self.net.load, self.net.sgen
        self.rated_demand_kw = float(load.p_mw.sum() * 1000)
        self.load_p = np.array([[self.day["load"][name]["p"][t] for name in load.profile] for t in range(STEPS)]) * load.p_mw.to_numpy() * demand_scale
        self.load_q = np.array([[self.day["load"][name]["q"][t] for name in load.profile] for t in range(STEPS)]) * load.q_mvar.to_numpy() * demand_scale
        self.peak_demand_kw = float(self.load_p.sum(axis=1).max() * 1000)
        names = [profiles["sgen_profile"][str(name)] for name in sgen.name]
        self.sgen_p = np.array([[self.day["pv"][name][t] for name in names] for t in range(STEPS)]) * sgen.p_mw.to_numpy()
        counts = {}
        for name in names:
            counts[name] = counts.get(name, 0) + 1
        self.pv_shape = np.array(self.day["pv"][max(sorted(counts), key=counts.get)])   # 0..1 over the day
        self.household = len(self.net.load)
        # Devices approved earlier in a queue run all day with the same rules as the request.
        self.fixed = []
        for number, device in enumerate(existing, start=1):
            index = pp.create_load(self.net, int(self.net.bus.index[self.net.bus.name == device.bus_id][0]), p_mw=0, q_mvar=0, name=f"approved_{number}")
            curve = ev_curve(device.p_kw, ev_energy_kwh, start)[0] if device.kind == "ev" else -device.p_kw * self.pv_shape
            self.fixed.append((index, curve / 1000))
        net_mw = self.load_p.sum(axis=1) - self.sgen_p.sum(axis=1) + sum((c for _, c in self.fixed), np.zeros(STEPS))
        self.source_vm = source_voltage(net_mw)
        self.device = pp.create_load(self.net, self.bus, p_mw=0, q_mvar=0, name="connection_request")
        self.settings = {**engine.solver_settings(self.net), "tolerance_mva": 1e-8}
        self.runs = 0

    def run(self, grid_kw):
        """grid_kw[t] > 0 draws from the grid at the connection point, < 0 feeds in."""
        out = {k: np.zeros(STEPS) for k in ("v_bus", "v_min", "v_max", "line", "trafo", "loss")}
        ok = np.ones(STEPS, dtype=bool)
        for t in range(STEPS):
            step = self.solve(t, grid_kw[t])
            for key in out:
                out[key][t] = step[key]
            ok[t] = step["ok"]
        out["ok"] = ok
        return out

    def solve(self, t, grid_kw):
        """One quarter-hour with grid_kw at the connection point."""
        net = self.net
        net.load.loc[net.load.index[:self.household], "p_mw"] = self.load_p[t]
        net.load.loc[net.load.index[:self.household], "q_mvar"] = self.load_q[t]
        for index, curve in self.fixed:
            net.load.at[index, "p_mw"] = curve[t]
        net.sgen["p_mw"] = self.sgen_p[t]
        net.load.at[self.device, "p_mw"] = grid_kw / 1000
        net.ext_grid["vm_pu"] = self.source_vm[t]
        try:
            pp.runpp(net, **self.settings)
        except LoadflowNotConverged as exc:
            raise ValueError(f"The power flow did not converge at {clock(t)}.") from exc
        self.runs += 1
        v = net.res_bus.vm_pu.to_numpy()
        out = {"v_bus": v[self.bus_pos], "v_min": v.min(), "v_max": v.max(), "line": net.res_line.loading_percent.max(),
               "trafo": net.res_trafo.loading_percent.max(), "loss": (net.res_line.pl_mw.sum() + net.res_trafo.pl_mw.sum()) * 1000}
        out["ok"] = bool(out["v_min"] >= self.limits.min_voltage_pu and out["v_max"] <= self.limits.max_voltage_pu
                         and out["line"] <= self.limits.max_line_loading_percent
                         and out["trafo"] <= self.limits.max_transformer_loading_percent)
        return out


def clock(step):
    return f"{step // 4:02d}:{step % 4 * 15:02d}"


def peak_start(network_id, day, p_kw, energy_kwh):
    """Plug-in step that puts the charging window on the day's demand peak: the unfavourable timing."""
    profile, load = day_profiles(network_id)["days"][day], build_network(network_id).load
    demand = [sum(profile["load"][name]["p"][t] * p for name, p in zip(load.profile, load.p_mw)) for t in range(STEPS)]
    window = max(1, math.ceil(energy_kwh / p_kw / HOURS))
    return max(0, min(int(np.argmax(demand)) - window // 2, STEPS - window))


def ev_curve(p_kw, energy_kwh, start_step, cap=None):
    """Charge at full power (or at cap[t] where given) from the plug-in time until the energy is delivered."""
    curve, left = np.zeros(STEPS), energy_kwh
    for t in range(start_step, STEPS):
        if left <= 1e-9:
            break
        power = min(p_kw if cap is None else min(p_kw, cap[t]), left / HOURS)
        curve[t], left = power, left - power * HOURS
    return curve, max(left, 0.0)


def battery_for_charger(device, kwh, kw):
    """Fill between 01:00 and 05:00, then supply the charger while it runs. Returns (battery kW, state of charge)."""
    power, soc, level = np.zeros(STEPS), np.zeros(STEPS), 0.0
    fill = min(kw, kwh / ONE_WAY_EFFICIENCY / 4)                    # spread over four hours
    for t in range(STEPS):
        if 4 <= t < 20 and level < kwh - 1e-9:
            charge = min(fill, (kwh - level) / ONE_WAY_EFFICIENCY / HOURS)
            power[t], level = charge, level + charge * ONE_WAY_EFFICIENCY * HOURS
        elif device[t] > 0 and level > 1e-9:
            discharge = min(kw, device[t], level * ONE_WAY_EFFICIENCY / HOURS)
            power[t], level = -discharge, level - discharge / ONE_WAY_EFFICIENCY * HOURS
        soc[t] = level
    return power, soc


def battery_for_solar(device, rated_kw, kwh, kw):
    """Store solar output above the feed-in share, empty evenly from 18:00. device is negative while feeding in."""
    power, soc, level = np.zeros(STEPS), np.zeros(STEPS), 0.0
    threshold = FEED_IN_SHARE * rated_kw
    for t in range(STEPS):
        surplus = -device[t] - threshold
        if surplus > 0 and level < kwh - 1e-9:
            charge = min(kw, surplus, (kwh - level) / ONE_WAY_EFFICIENCY / HOURS)
            power[t], level = charge, level + charge * ONE_WAY_EFFICIENCY * HOURS
        elif t >= 72 and level > 1e-9:
            discharge = min(kw, level * ONE_WAY_EFFICIENCY / HOURS, kwh * ONE_WAY_EFFICIENCY / 6)   # over six hours
            power[t], level = -discharge, level - discharge / ONE_WAY_EFFICIENCY * HOURS
        soc[t] = level
    return power, soc


def _summary(result, device, limits, wanted_kwh, battery=None):
    bad = ~result["ok"]
    low_t, high_t = int(result["v_min"].argmin()), int(result["v_max"].argmax())
    spans, start = [], None
    for t in range(STEPS + 1):
        if t < STEPS and bad[t] and start is None:
            start = t
        elif (t == STEPS or not bad[t]) and start is not None:
            spans.append(f"{clock(start)}–{clock(t)}")
            start = None
    delivered = float(np.abs(device).sum() * HOURS)
    return {"quarter_hours_outside": int(bad.sum()), "hours_outside": round(float(bad.sum()) * HOURS, 2), "when": spans[:6],
            "lowest_v": round(float(result["v_min"][low_t]), 4), "lowest_v_at": clock(low_t),
            "highest_v": round(float(result["v_max"][high_t]), 4), "highest_v_at": clock(high_t),
            "max_line": round(float(result["line"].max()), 1), "max_trafo": round(float(result["trafo"].max()), 1),
            "loss_kwh": round(float(result["loss"].sum() * HOURS), 2),
            "energy_kwh": round(delivered, 2), "energy_wanted_kwh": round(wanted_kwh, 2),
            "energy_missing_kwh": round(max(wanted_kwh - delivered, 0.0), 2), "fits": not bool(bad.any())}


def _pack(key, title, result, device, summary, battery=None, soc=None, passes=None):
    series = {"v_bus": [round(float(x), 4) for x in result["v_bus"]], "v_min": [round(float(x), 4) for x in result["v_min"]],
              "v_max": [round(float(x), 4) for x in result["v_max"]], "line": [round(float(x), 1) for x in result["line"]],
              "trafo": [round(float(x), 1) for x in result["trafo"]], "device_kw": [round(float(x), 2) for x in device],
              "ok": [bool(x) for x in result["ok"]]}
    if battery is not None:
        series["battery_kw"] = [round(float(x), 2) for x in battery]
        series["soc_kwh"] = [round(float(x), 2) for x in soc]
    return {"key": key, "title": title, "summary": summary, "series": series, **({"passes": passes} if passes else {})}


def simulate(network_id, request: ConnectionRequest, day="auto", battery_kwh=0.0, battery_kw=0.0,
             control=True, ev_energy_kwh=30.0, ev_start_hour=None, demand_scale=1.0, existing=(), measures=(), limits=None):
    """Today, the request as asked, the request under automatic control, and optionally with a battery."""
    if request.bus_id not in set(connection_buses(network_id)):
        raise ValueError("Connection bus is not supported by the selected network")
    if not (0 <= battery_kwh <= 100 and 0 <= battery_kw <= 50 and 1 <= ev_energy_kwh <= 150 and (ev_start_hour is None or 0 <= ev_start_hour <= 23)
            and 0.5 <= demand_scale <= 3):
        raise ValueError("Battery up to 100 kWh / 50 kW, daily EV energy 1–150 kWh, plug-in hour 0–23, demand factor 0.5–3.")
    if any(d.bus_id not in set(connection_buses(network_id)) for d in existing):
        raise ValueError("Connection bus is not supported by the selected network")
    day = DAY_FOR[request.kind] if day == "auto" else day
    if day not in ("winter", "summer"):
        raise ValueError("day must be auto, winter or summer")
    if day_profiles(network_id) is None:
        raise ValueError("This network has no time profiles; the day simulation needs a packaged SimBench network.")
    limits = limits or StudyLimits(**study_profile(network_id)["limits"])
    ev = request.kind == "ev"
    start = peak_start(network_id, day, request.p_kw, ev_energy_kwh) if ev_start_hour is None else int(round(ev_start_hour * 4))
    study = DayStudy(network_id, day, request.bus_id, limits, demand_scale, existing, ev_energy_kwh, start, measures)
    if ev:
        device, _ = ev_curve(request.p_kw, ev_energy_kwh, start)
        wanted = float(device.sum() * HOURS)
    else:
        device = -request.p_kw * study.pv_shape
        wanted = float(-device.sum() * HOURS)

    scenarios = []
    today = study.run(np.zeros(STEPS))
    scenarios.append(_pack("today", "Today, without the request", today, np.zeros(STEPS), _summary(today, np.zeros(STEPS), limits, 0.0)))
    asked = study.run(device)
    scenarios.append(_pack("request", "With the request, uncontrolled", asked, device, _summary(asked, device, limits, wanted)))

    if control:
        # Closed loop: every pass is a full day of power flows; the device is reduced only where a pass found a problem.
        cap = np.full(STEPS, request.p_kw)
        curve, result, passes = device.copy(), asked, []
        problem_caused = (~asked["ok"]) & today["ok"]
        for number in range(1, MAX_PASSES + 1):
            bad = (~result["ok"]) & (np.abs(curve) > 1e-9)
            passes.append({"pass": number, "quarter_hours_outside": int((~result["ok"]).sum()), "reduced_now": int(bad.sum()),
                           "action": "none needed" if not bad.any() else ("dim the charger to 4.2 kW in those quarter-hours" if ev
                                     else "curtail the solar output in those quarter-hours")})
            if not bad.any():
                break
            if ev:
                already = cap[bad] <= DIM_KW + 1e-9
                if already.all():
                    passes[-1]["action"] = "already at 4.2 kW; dimming alone is not enough"
                    break
                cap[bad] = DIM_KW
                curve, _ = ev_curve(request.p_kw, ev_energy_kwh, start, cap)
            else:
                # Halve the feed-in where it is still too high; earlier passes keep their reductions.
                cap[bad] = np.minimum(cap[bad], np.abs(curve[bad])) * 0.5
                curve = -np.minimum(request.p_kw * study.pv_shape, cap)
            result = study.run(curve)
        title = "With automatic dimming (§14a)" if ev else "With automatic curtailment"
        scenarios.append(_pack("controlled", title, result, curve, _summary(result, curve, limits, wanted), passes=passes))
        scenarios[-1]["summary"]["caused_by_request"] = int(problem_caused.sum())

    if battery_kwh > 0 and battery_kw > 0:
        if ev:
            batt, soc = battery_for_charger(device, battery_kwh, battery_kw)
        else:
            batt, soc = battery_for_solar(device, request.p_kw, battery_kwh, battery_kw)
        with_battery = study.run(device + batt)
        summary = _summary(with_battery, device, limits, wanted)
        summary["battery_cycled_kwh"] = round(float(np.clip(batt, 0, None).sum() * HOURS), 2)
        scenarios.append(_pack("battery", f"With a {battery_kwh:g} kWh / {battery_kw:g} kW battery", with_battery, device + batt,
                               summary, battery=batt, soc=soc))

    return {"network": network_id, "request": {"kind": request.kind, "bus": request.bus_id, "p": request.p_kw},
            "day": {"key": day, "date": study.day["date"], "why": study.day["why"], "source_vm_pu": SOURCE_VM,
                    "source_vm_by_quarter_hour": [float(v) for v in study.source_vm],
                    "quarter_hours_importing": int((study.source_vm == SOURCE_VM["import"]).sum()),
                    "peak_demand_kw": round(study.peak_demand_kw, 1), "peak_solar_kw": study.day["peak_solar_kw"],
                    "sum_of_rated_demand_kw": round(study.rated_demand_kw, 1), "demand_scale": demand_scale,
                    "coincidence": round(study.peak_demand_kw / study.rated_demand_kw, 3)},
            "existing": len(existing), "measures": [m.model_dump(mode="json") for m in measures],
            "ev": {"energy_kwh": ev_energy_kwh, "start": clock(start), "start_rule": "on the demand peak" if ev_start_hour is None else "chosen"} if ev else None,
            "limits": limits.model_dump(), "times": [clock(t) for t in range(STEPS)], "scenarios": scenarios,
            "power_flows": study.runs, "assumptions": ASSUMPTIONS,
            "verdict_label": "Engineering review required; no connection approval."}
