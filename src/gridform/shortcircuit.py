"""IEC 60909 short-circuit check for one connection request: do the fuses still carry the load and trip, does the station withstand?

Fuse sizes, switchgear and inverter data are not in the network models. They are stated planning
assumptions, returned with every result and overridable through ShortCircuitSettings.
"""
import math
import warnings
import numpy as np
import pandapower.shortcircuit as sc
from . import engine, sequence
from .models import ConnectionRequest, ShortCircuitSettings, StudyInput, StudyLimits, UncertaintySweep
from .network import build_network, connection_buses, study_profile, tree

FUSES_A = (35, 50, 63, 80, 100, 125, 160, 200, 250, 315, 400)
CONNECTION_FUSE_A = 63
CONNECTION_FUSE_MARGIN = 1.25
INVERTER_K = 1.2
ASSUMPTIONS = [
    f"PV inverters feed {INVERTER_K} x their rated current into a fault (planning value). EV chargers feed nothing.",
    "Fuse data is not in the network model. All fuse sizes are assumptions.",
    "Feeder fuse: the largest standard gG rating (35-400 A) that is not above the rating of the feeder's first cable "
    "and that still trips on a fault at the weakest bus of the feeder.",
    "The cable rating that caps the feeder fuse is read from the network as built, before any measure: a parallel cable does not change the fuse already installed.",
    f"House connection fuse: {CONNECTION_FUSE_A} A gG, or the next standard rating at or above "
    f"{CONNECTION_FUSE_MARGIN} x the request's phase current if that is larger.",
    "Feeder load: the highest current in the feeder's first cable over the study's high-demand cases, "
    "and also the high-generation cases for PV. It comes from a balanced power flow.",
    "Feeder reach is shown for information. It is a property of the existing network under the assumed fuse size.",
    "Trip ratio: planning value; the exact value comes from the fuse's time-current curve.",
    "Station switchgear short-circuit rating assumed (25 kA unless entered); the real value is on the switchgear nameplate.",
    "Voltage factor c = 1.1 for maximum and 0.95 for minimum currents (low voltage, 10 % tolerance).",
    "Minimum currents leave out inverter contributions; loads are ignored (IEC 60909 equivalent voltage source).",
    *sequence.ASSUMPTIONS.values(),
]
ERRORS = (ValueError, KeyError, IndexError, NotImplementedError, np.linalg.LinAlgError)


def _currents(net):
    """Ik''max (three-phase) and Ik1,min (single-phase) at every bus, in kA."""
    result = {}
    for key, case, fault in (("ik3_max_ka", "max", "3ph"), ("ik1_min_ka", "min", "1ph")):
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                sc.calc_sc(net, case=case, fault=fault)
        except ERRORS as exc:
            raise ValueError(f"The short-circuit calculation failed for this network: {exc}") from exc
        values = net.res_bus_sc.ikss_ka
        if not np.isfinite(values.to_numpy(dtype=float)).all():
            raise ValueError("The short-circuit calculation gave no finite currents for this network.")
        result[key] = {int(bus): float(value) for bus, value in values.items()}
    return result


def _inverters(net):
    rated = np.hypot(net.sgen.p_mw, net.sgen.q_mvar)
    net.sgen["sn_mva"] = net.sgen.sn_mva.fillna(rated) if "sn_mva" in net.sgen.columns else rated
    net.sgen["k"] = INVERTER_K


def _largest(ratings, ceiling):
    fitting = [a for a in ratings if a <= ceiling + 1e-9]
    return float(fitting[-1]) if fitting else None


def _feeder_currents(network_id, request, existing, measures, line_position):
    """Highest current in one line before and after the request, in A, over the study cases that load the feeder most."""
    profile = study_profile(network_id)
    study = engine.assess(StudyInput(network_id=network_id, request=request, existing=tuple(existing),
                                     measures=tuple(measures), limits=StudyLimits(**profile["limits"]),
                                     uncertainty=UncertaintySweep(**profile["sweep"])))
    if study["status"] != "ok":
        raise ValueError("The power flow for the feeder load did not converge for this network.")
    scenarios = {"high_demand", "high_generation"} if request.kind == "pv" else {"high_demand"}
    cases = [c for c in study["cases"] if c["scenario"] in scenarios]
    return tuple(max(c[phase]["lines"][line_position]["current_a"] for c in cases) for phase in ("baseline", "proposed"))


def check(network_id, request: ConnectionRequest, existing=(), measures=(), settings=None):
    """Fault currents before and after the request, the fuse and switchgear verdicts, and the profile along the feeder."""
    settings = settings if isinstance(settings, ShortCircuitSettings) else ShortCircuitSettings.model_validate(settings or {})
    allowed = set(connection_buses(network_id))
    if request.bus_id not in allowed or any(d.bus_id not in allowed for d in existing):
        raise ValueError("Connection bus is not supported by the selected network")
    net = build_network(network_id)
    engine.preflight(net)
    if len(net.trafo) != 1:
        raise ValueError("The short-circuit check needs exactly one transformer in the network.")
    lv, info = tree(net)
    bus = int(net.bus.index[net.bus.name == request.bus_id][0])
    feeder = info[bus]["feeder"]
    first = info[feeder]["line"]
    cable_a = float(net.line.at[first, "max_i_ka"] * net.line.at[first, "parallel"] * 1000)
    by_cable_a = _largest(FUSES_A, cable_a)
    if settings.feeder_fuse_a is None and by_cable_a is None:
        raise ValueError(f"The feeder cable is rated {cable_a:.0f} A, below the smallest standard fuse. Set feeder_fuse_a.")
    engine.apply_measures(net, measures)
    sequence.add_sequence_data(net, {"s_sc_max_mva": settings.s_sc_max_mva, "s_sc_min_mva": settings.s_sc_min_mva})
    for number, device in enumerate(existing, start=1):
        engine._add_device(net, device, {"pv_scale": 1.0}, f"approved_{number}")
    _inverters(net)
    before = _currents(net)
    engine._add_device(net, request, {"pv_scale": 1.0}, "connection_request")
    _inverters(net)
    after = _currents(net)

    # Feeder fuse: carried by the first cable and still tripping at the weakest bus of the feeder (network without the request).
    weakest = min((b for b in info if info[b]["feeder"] == feeder), key=lambda b: (before["ik1_min_ka"][b], b))
    weakest_ka = before["ik1_min_ka"][weakest]
    by_reach_a = _largest(FUSES_A, weakest_ka * 1000 / settings.trip_ratio)
    if settings.feeder_fuse_a is not None:
        fuse_a = settings.feeder_fuse_a
    else:
        fuse_a = min(by_cable_a, by_reach_a) if by_reach_a is not None else float(FUSES_A[0])

    # House connection fuse: sized from the request's phase current.
    vn_kv = float(net.bus.at[bus, "vn_kv"])
    request_kva = math.hypot(request.p_kw, request.q_kvar)
    phase_a = request_kva / (math.sqrt(3) * vn_kv)
    if settings.connection_fuse_a is not None:
        connection_a = settings.connection_fuse_a
    else:
        larger = [a for a in FUSES_A if a >= CONNECTION_FUSE_MARGIN * phase_a - 1e-9]
        if not larger:
            raise ValueError(f"The request draws {phase_a:.0f} A per phase, above the largest standard fuse. Set connection_fuse_a.")
        connection_a = float(max(CONNECTION_FUSE_A, larger[0]))

    load_before_a, load_after_a = _feeder_currents(network_id, request, existing, measures, list(net.line.index).index(first))

    path, node = [], bus
    while node is not None:
        path.append(node)
        node = info[node]["parent"]
    profile = [{"bus": str(net.bus.at[b, "name"]), "dist_m": round(info[b]["dist_m"], 1),
                "ik3_max_ka": after["ik3_max_ka"][b], "ik1_min_ka": after["ik1_min_ka"][b]} for b in path[::-1]]
    ik1_min = min(before["ik1_min_ka"][bus], after["ik1_min_ka"][bus])
    feeder_trip_ka = settings.trip_ratio * fuse_a / 1000
    connection_trip_ka = settings.trip_ratio * connection_a / 1000
    station_before_ka, station_ka = before["ik3_max_ka"][lv], after["ik3_max_ka"][lv]
    sk_kva = math.sqrt(3) * vn_kv * before["ik3_max_ka"][bus] * 1000
    ratio = sk_kva / request_kva if request_kva > 0 else None
    cable = str(net.line.at[first, "name"])
    reach_holds = ik1_min >= feeder_trip_ka and (by_reach_a is not None or settings.feeder_fuse_a is not None)
    load_holds = load_after_a <= fuse_a
    station_holds = station_ka <= settings.switchgear_ka
    cases = "high-demand and high-generation cases" if request.kind == "pv" else "high-demand cases"
    checks = [
        {"key": "feeder_fuse_carries_load", "title": "Feeder fuse carries the load", "value": load_after_a,
         "value_before": load_before_a, "limit": fuse_a, "unit": "A", "holds": load_holds, "counts": True,
         "caused_by_request": not load_holds and load_before_a <= fuse_a,
         "detail": f"The highest current in the feeder's first cable {cable} over the {cases} is {load_after_a:.0f} A "
                   f"with the request and {load_before_a:.0f} A without it. The feeder fuse is {fuse_a:.0f} A."},
        {"key": "connection_fuse_trips", "title": "House connection fuse trips on a fault at the home", "value": ik1_min,
         "limit": connection_trip_ka, "unit": "kA", "holds": ik1_min >= connection_trip_ka, "counts": True,
         "detail": f"The smallest fault current at {request.bus_id} is {ik1_min:.2f} kA. The {connection_a:.0f} A house "
                   f"connection fuse needs at least {settings.trip_ratio:g} x {connection_a:.0f} A = {connection_trip_ka:.2f} kA to trip fast."},
        {"key": "feeder_reach", "title": "Feeder fuse trips on a fault at the home (information)", "value": ik1_min,
         "limit": feeder_trip_ka, "unit": "kA", "holds": reach_holds, "counts": False, "caused_by_request": False,
         "detail": f"The {fuse_a:.0f} A feeder fuse needs at least {settings.trip_ratio:g} x {fuse_a:.0f} A = {feeder_trip_ka:.2f} kA "
                   f"to trip fast. The smallest fault current at {request.bus_id} is {ik1_min:.2f} kA. This is a property of "
                   "the existing network under the assumed fuse size; the request does not change it."},
        {"key": "switchgear_withstands", "title": "Station switchgear withstands the fault current", "value": station_ka,
         "value_before": station_before_ka, "limit": settings.switchgear_ka, "unit": "kA", "holds": station_holds,
         "counts": True, "caused_by_request": not station_holds and station_before_ka <= settings.switchgear_ka,
         "detail": f"The largest fault current at the station busbar is {station_ka:.2f} kA. "
                   f"The switchgear is rated {settings.switchgear_ka:g} kA."},
    ]
    if by_reach_a is None and settings.feeder_fuse_a is None:
        checks[2]["detail"] += (f" Even the smallest standard fuse ({FUSES_A[0]} A) does not trip fast on a fault at "
                                f"{net.bus.at[weakest, 'name']}, the weakest bus of the feeder.")
    assumed = {"feeder_fuse_carries_load": settings.feeder_fuse_a is None, "connection_fuse_trips": settings.connection_fuse_a is None,
               "switchgear_withstands": "switchgear_ka" not in settings.model_fields_set}
    for c in checks:
        c["assumed_limit"] = assumed.get(c["key"], False)
    failed = [c for c in checks if c["counts"] and not c["holds"]]
    status = "ok" if not failed else "check" if all(c["assumed_limit"] for c in failed) else "fails"
    assumptions = list(ASSUMPTIONS)
    if (settings.s_sc_max_mva, settings.s_sc_min_mva) != (sequence.SOURCE["s_sc_max_mva"], sequence.SOURCE["s_sc_min_mva"]):
        assumptions.append(f"Upstream fault level set for this check: {settings.s_sc_max_mva:g} MVA maximum, {settings.s_sc_min_mva:g} MVA minimum.")
    return {
        "network_id": network_id, "bus_id": request.bus_id, "kind": request.kind,
        "holds": not failed, "status": status,
        "status_note": {"ok": "Every check holds.",
                        "check": "A check fails only against a value this tool assumed (a fuse size or the switchgear rating). Repeat it with the operator's real data.",
                        "fails": "A check fails against a fuse size or switchgear rating entered for this check."}[status],
        "fault_currents": {phase: {key: values[key][bus] for key in values} for phase, values in (("before", before), ("after", after))},
        "station": {"bus": str(net.bus.at[lv, "name"]), "ik3_max_ka": station_ka},
        "feeder_fuse": {"rating_a": fuse_a, "by_cable_a": by_cable_a, "by_reach_a": by_reach_a,
                        "weakest_bus": str(net.bus.at[weakest, "name"]), "weakest_ik1_min_ka": weakest_ka,
                        "assumed": settings.feeder_fuse_a is None},
        "connection_fuse": {"rating_a": connection_a, "assumed": settings.connection_fuse_a is None,
                            "trip_current_ka": connection_trip_ka},
        "grid_strength": {"sk_kva": sk_kva, "request_kva": request_kva, "ratio": ratio,
                          "detail": "Short-circuit power shows how stiff the grid is at this home. "
                                    "A low ratio to the device's power means the device changes the voltage more."},
        "profile": profile, "checks": checks, "settings": settings.model_dump(mode="json"), "assumptions": assumptions,
    }
