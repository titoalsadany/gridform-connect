"""The smallest battery that lets a request through one day without breaking a limit, and its schedule.

The real power flow gives, for every quarter-hour, how much the connection point may draw (charger) or feed in
(solar). A linear programme then sizes the battery and plans charging and discharging so the customer loses
nothing. The plan is checked again with the full day of power flows and compared with the fixed battery rule.
"""
import math

import numpy as np
from scipy.optimize import linprog

from .models import ConnectionRequest, StudyLimits
from .network import connection_buses, day_profiles, study_profile
from .timeseries import (DAY_FOR, HOURS, ONE_WAY_EFFICIENCY, STEPS, DayStudy, battery_for_charger, battery_for_solar, clock,
                         ev_curve, peak_start)

STEP_KW = 0.1          # resolution of the grid cap
TIGHTEN_KW = 0.2       # cap reduction where the check still finds a problem
MAX_ROUNDS = 3
POWER_WEIGHT = 0.5     # objective: kWh + 0.5 x kW
THROUGHPUT_WEIGHT = 0.1   # per kWh moved; above 0.05, charging and discharging at once to waste energy never pays
FIXED_SIZES = (5, 10, 15, 20, 30, 40)
ASSUMPTIONS = [
    "The plan knows the whole day's demand and solar in advance. A real controller has forecasts, so this is the best case: a real battery may need to be larger.",
    "One day only, the day the study picks; other days of the year are not checked.",
    f"Charging and discharging each lose {100 - ONE_WAY_EFFICIENCY * 100:g} %; the battery ends the day as full as it started.",
    f"Size is chosen to minimise kWh + {POWER_WEIGHT:g} x kW + {THROUGHPUT_WEIGHT:g} per kWh moved. The small penalty stops the battery from cycling without need or wasting energy by charging and discharging at once.",
    "The battery sits at the customer's connection point. It never feeds the grid beyond covering the device, and it never charges from the grid at a solar site.",
    "The charger keeps its full power and plug-in time; solar is never curtailed.",
    "The plan is constrained to deliver the device's full energy, so the delivered energy is an input of the optimisation, not a measured result.",
]


def _spans(steps):
    spans, start = [], None
    for t in range(STEPS + 1):
        if t < STEPS and t in steps and start is None:
            start = t
        elif (t == STEPS or t not in steps) and start is not None:
            spans.append(f"{clock(start)}–{clock(t)}")
            start = None
    return spans


def grid_cap(study, device, sign, request_ok, p_kw, max_kw):
    """Largest exchange per quarter-hour that keeps every limit (to STEP_KW), and the steps outside even at zero."""
    top = np.minimum(p_kw, device + max_kw)
    full = study.run(sign * top)
    cap, blocked = top.copy(), []
    for t in np.flatnonzero(~full["ok"]):
        lo, hi = (device[t], top[t]) if request_ok[t] else (0.0, top[t])
        if not request_ok[t] and not study.solve(t, 0.0)["ok"]:
            cap[t] = 0.0
            blocked.append(int(t))
            continue
        while hi - lo > STEP_KW:
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if study.solve(t, sign * mid)["ok"] else (lo, mid)
        cap[t] = lo
    return cap, blocked


def plan(device, cap, sign, max_kwh, max_kw):
    """Linear programme over x = [charge(96), discharge(96), state at step start(96), kWh, kW]. None if infeasible."""
    n, c0, d0, s0, e, p = 3 * STEPS + 2, 0, STEPS, 2 * STEPS, 3 * STEPS, 3 * STEPS + 1
    eq, ub, rhs = np.zeros((STEPS, n)), [], []
    for t in range(STEPS):
        eq[t, s0 + (t + 1) % STEPS], eq[t, s0 + t] = 1, -1
        eq[t, c0 + t], eq[t, d0 + t] = -ONE_WAY_EFFICIENCY * HOURS, HOURS / ONE_WAY_EFFICIENCY
        for row_sign, bound in ((sign, cap[t] - device[t]), (-sign, device[t])):
            row = np.zeros(n)
            row[c0 + t], row[d0 + t] = row_sign, -row_sign      # EV: grid = device + c - d; PV: fed in = device - c + d
            ub.append(row), rhs.append(bound)
        for var, size in ((s0 + t, e), (c0 + t, p), (d0 + t, p)):
            row = np.zeros(n)
            row[var], row[size] = 1, -1
            ub.append(row), rhs.append(0.0)
    cost = np.zeros(n)
    cost[c0:s0] = THROUGHPUT_WEIGHT * HOURS
    cost[e], cost[p] = 1.0, POWER_WEIGHT
    bounds = [(0, None)] * (3 * STEPS) + [(0, max_kwh), (0, max_kw)]
    res = linprog(cost, A_ub=np.array(ub), b_ub=np.array(rhs), A_eq=eq, b_eq=np.zeros(STEPS), bounds=bounds, method="highs")
    if res.status != 0:
        return None
    x = res.x
    return {"charge": np.clip(x[c0:d0], 0, None), "discharge": np.clip(x[d0:s0], 0, None), "start_soc": x[s0:e], "kwh": x[e], "kw": x[p]}


def _fixed(study, device, sign, p_kw, kwh, kw):
    if sign > 0:
        batt, _ = battery_for_charger(device, kwh, kw)
        grid = device + batt
    else:
        batt, _ = battery_for_solar(-device, p_kw, kwh, kw)
        grid = -device + batt
    bad = int((~study.run(grid)["ok"]).sum())
    return {"kwh": kwh, "kw": kw, "quarter_hours_outside": bad, "battery_delivered_kwh": round(float(np.clip(-batt, 0, None).sum() * HOURS), 2)}


def optimise(network_id, request: ConnectionRequest, day="auto", demand_scale=1.0, ev_energy_kwh=30.0, ev_start_hour=None,
             existing=(), measures=(), limits=None, max_kwh=40.0, max_kw=22.0):
    """Smallest battery (kWh, kW) and its 96-step schedule so the day has no quarter-hour outside limits."""
    buses = set(connection_buses(network_id))
    if request.bus_id not in buses or any(d.bus_id not in buses for d in existing):
        raise ValueError("Connection bus is not supported by the selected network")
    if not (0 < max_kwh <= 100 and 0 < max_kw <= 50 and 1 <= ev_energy_kwh <= 150 and (ev_start_hour is None or 0 <= ev_start_hour <= 23)
            and 0.5 <= demand_scale <= 3):
        raise ValueError("Battery up to 100 kWh / 50 kW, daily EV energy 1–150 kWh, plug-in hour 0–23, demand factor 0.5–3.")
    day = DAY_FOR[request.kind] if day == "auto" else day
    if day not in ("winter", "summer"):
        raise ValueError("day must be auto, winter or summer")
    if day_profiles(network_id) is None:
        raise ValueError("This network has no time profiles; the day simulation needs a packaged SimBench network.")
    limits = limits or StudyLimits(**study_profile(network_id)["limits"])
    ev = request.kind == "ev"
    sign = 1 if ev else -1
    start = peak_start(network_id, day, request.p_kw, ev_energy_kwh) if ev_start_hour is None else int(round(ev_start_hour * 4))
    study = DayStudy(network_id, day, request.bus_id, limits, demand_scale, existing, ev_energy_kwh, start, measures)
    device = ev_curve(request.p_kw, ev_energy_kwh, start)[0] if ev else request.p_kw * study.pv_shape   # magnitude, kW
    wanted = float(device.sum() * HOURS)
    alone = study.run(sign * device)
    base = {"network": network_id, "request": {"kind": request.kind, "bus": request.bus_id, "p": request.p_kw},
            "day": {"key": day, "date": study.day["date"], "demand_scale": demand_scale},
            "ev": {"energy_kwh": ev_energy_kwh, "start": clock(start)} if ev else None,
            "limits": limits.model_dump(), "request_alone": {"quarter_hours_outside": int((~alone["ok"]).sum()),
                                                             "when": _spans(set(np.flatnonzero(~alone["ok"]).tolist()))},
            "bounds": {"max_kwh": max_kwh, "max_kw": max_kw}, "assumptions": ASSUMPTIONS,
            "verdict_label": "Engineering review required; no connection approval."}
    if alone["ok"].all():
        return {**base, "feasible": True, "needed": False, "battery": {"kwh": 0.0, "kw": 0.0}, "verified": {"power_flows": study.runs},
                "message": "The request fits this day without a battery."}

    cap, blocked = grid_cap(study, device, sign, alone["ok"], request.p_kw, max_kw)

    def refuse(reason, steps):
        return {**base, "feasible": False, "needed": True, "reason": reason, "cannot_cover": _spans(set(steps)),
                "battery": None, "schedule": None, "verified": {"power_flows": study.runs}}

    if blocked:
        return refuse("The grid is already outside its limits at these times without the request. A battery at this connection cannot fix that.", blocked)
    short = np.flatnonzero(device - cap > max_kw + 1e-9)
    if len(short):
        return refuse(f"At these times the grid takes less than the device needs minus {max_kw:g} kW. A battery of up to {max_kw:g} kW cannot close the gap.", short)
    for rounds in range(1, MAX_ROUNDS + 2):
        result = plan(device, cap, sign, max_kwh, max_kw)
        if result is None:
            return refuse(f"No battery of up to {max_kwh:g} kWh and {max_kw:g} kW can cover the times when the grid takes less than the device needs.",
                          np.flatnonzero(device > cap + 1e-9))
        charge, discharge = np.round(result["charge"], 3), np.round(result["discharge"], 3)
        grid = np.round(device + sign * (charge - discharge), 3)
        checked = study.run(sign * grid)
        if checked["ok"].all():
            break
        if rounds > MAX_ROUNDS:
            return refuse(f"The power flow check still finds quarter-hours outside the limits after {MAX_ROUNDS} rounds.", np.flatnonzero(~checked["ok"]))
        cap[~checked["ok"]] = np.maximum(cap[~checked["ok"]] - TIGHTEN_KW, 0.0)

    kwh, kw = math.ceil(result["kwh"] * 100 - 1e-6) / 100, math.ceil(result["kw"] * 100 - 1e-6) / 100
    soc = np.roll(result["start_soc"], -1)    # state at the end of each quarter-hour
    same = _fixed(study, device, sign, request.p_kw, max(math.ceil(kwh * 2) / 2, 0.5), max(math.ceil(kw * 2) / 2, 0.5))
    smallest = next((size for size in FIXED_SIZES if _fixed(study, device, sign, request.p_kw, size, max_kw)["quarter_hours_outside"] == 0), "none")
    rounded = lambda values: [round(float(x), 3) for x in values]
    return {**base, "feasible": True, "needed": True, "battery": {"kwh": kwh, "kw": kw},
            "schedule": {"times": [clock(t) for t in range(STEPS)], "grid_kw": rounded(grid), "charge_kw": rounded(charge),
                         "discharge_kw": rounded(discharge), "soc_kwh": rounded(soc), "device_kw": rounded(device), "cap_kw": rounded(cap)},
            "verified": {"quarter_hours_outside": int((~checked["ok"]).sum()), "rounds": rounds, "power_flows": study.runs},
            "fixed_rule": {"same_size": same, "smallest_working_kwh": smallest, "sizes_tried_kwh": list(FIXED_SIZES), "kw_for_sizes": max_kw},
            "energy": {"wanted_kwh": round(wanted, 2), "delivered_kwh": round(float(device.sum() * HOURS), 2), "delivered_is_by_construction": True,
                       "losses_kwh": round(float((charge - discharge).sum() * HOURS), 3),
                       "battery_delivered_kwh": round(float(discharge.sum() * HOURS), 2)}}
