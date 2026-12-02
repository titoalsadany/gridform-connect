"""Grid health: the grid's own problems with zero requests, its repair options, and the delta-only request check.

Every verdict is one full engine study (all scenario cases x load samples). The zero-request study is the network
with a 0 kW device at its first connection point, which is the grid as it stands. A request check blames only what
the requests change: each problem is compared with the same case of the zero-request study under the same repairs.
"""
from collections import OrderedDict
from copy import deepcopy
from itertools import combinations
import json
import re
from threading import Lock

from . import batch, engine, planner, reinforce
from .fixes import HOLDS
from .models import CABLE_END, ConnectionRequest, Measure, StudyInput, StudyLimits, UncertaintySweep
from .network import build_network, connection_buses, study_profile, tree

ASSUMPTIONS = ("default", "stress")
STRESS_SWEEP = {"load_scale_min": 0.7, "load_scale_max": 1.0, "samples": 4}
MAX_STUDIES = 12            # one grid-health call: the baseline and every option together
MAX_REPAIRS = planner.MAX_MEASURES
MAX_REQUESTS = planner.MAX_AREA_REQUESTS
# A problem the grid already had is "worse" when its margin drops by more than this (0.05 pp of voltage, 0.05 % loading).
WORSE_BY = {"voltage_low": 0.0005, "voltage_high": 0.0005, "line_loading": 0.05, "transformer_loading": 0.05}
STATUS_ORDER = {"new": 0, "worse": 1, "existing": 2}
DECISION_KEYS = ("as_is", "limit_power", "dim_14a", "reject")
WORST_KEYS = ("vmin", "vmax", "max_line_loading", "transformer_loading", "binding")
CACHE_SIZE = 64

_CACHE: "OrderedDict[str, dict]" = OrderedDict()
_CACHE_LOCK = Lock()


def _cached(key, compute):
    """compute() once per key; every caller gets its own copy."""
    key = json.dumps(key, sort_keys=True)
    with _CACHE_LOCK:
        if key in _CACHE:
            _CACHE.move_to_end(key)
            return deepcopy(_CACHE[key])
    value = compute()
    if isinstance(value, dict) and (value.get("unresolved") or value.get("status") == "error"):
        return value  # a calculation that did not finish is not kept: "Check again" really calculates again
    with _CACHE_LOCK:
        _CACHE[key] = deepcopy(value)
        while len(_CACHE) > CACHE_SIZE:
            _CACHE.popitem(last=False)
    return value


def load_sweep(network_id, assumption):
    """The load samples of a load assumption: "default" is the network's own range, "stress" the stress test."""
    if assumption == "default":
        return UncertaintySweep(**study_profile(network_id)["sweep"])
    if assumption == "stress":
        return UncertaintySweep(**STRESS_SWEEP)
    raise ValueError(f"Unknown load assumption: {assumption}")


def _repairs(repairs):
    repairs = [Measure.model_validate(m) for m in repairs]
    kinds = [m.kind for m in repairs]
    if len(repairs) > MAX_REPAIRS or any(kinds.count(k) > 1 for k in planner.ONE_PER_GRID):
        raise ValueError(f"Repairs take at most {MAX_REPAIRS} measures and one tap step and one transformer size")
    return repairs


def _dump(measures):
    return [m.model_dump(mode="json") for m in measures]


def _study(network_id, assumption, devices, measures):
    """One engine study of these devices with these measures. Like planner._area_run, it passes by the single-request
    study's limit of 50 devices, because a request check runs every request of the area at once."""
    devices = list(devices) or [ConnectionRequest(bus_id=connection_buses(network_id)[0], p_kw=0)]
    return engine.assess(StudyInput.model_construct(
        network_id=network_id, request=devices[-1], existing=tuple(devices[:-1]), measures=tuple(measures),
        limits=StudyLimits(**study_profile(network_id)["limits"]), uncertainty=load_sweep(network_id, assumption)))


def _zero(network_id, assumption, measures):
    """The zero-request study of the grid with these measures."""
    return _cached(["zero", network_id, assumption, _dump(measures)], lambda: _study(network_id, assumption, (), measures))


class _Net:
    """What the summaries need from the network: its low-voltage buses and the case labels."""

    def __init__(self, network_id):
        self.net = build_network(network_id)
        self.lv = {str(n) for n in self.net.bus.name[self.net.bus.vn_kv < 1.0]}
        self.labels = {s["id"]: s.get("label", s["id"]) for s in study_profile(network_id)["scenarios"]}

    def paths(self):
        """{bus name: the set of line names from the LV busbar to it}, for every bus of the radial LV network."""
        _, info = tree(self.net)
        name = lambda table, i: str(self.net[table].at[i, "name"])
        out = {}
        for bus in info:
            lines, at = set(), bus
            while info[at]["line"] is not None:
                lines.add(name("line", info[at]["line"]))
                at = info[at]["parent"]
            out[name("bus", bus)] = lines
        return out


def reason(result, net, of=""):
    """Why a study did not finish, in plain words, at the first case that failed; None when it finished."""
    if result["status"] == "ok":
        return None
    for case in result["cases"]:
        for phase in ("proposed", "baseline"):
            error = case[phase].get("error") or ""
            if case[phase]["status"] != "ok":
                where = (f'in case "{net.labels.get(case["scenario"], case["scenario"])}" at '
                         f'{round(case["load_multiplier"] * 100, 1):g} % load{of}')
                if "converge" in error.lower():
                    return f"The load flow did not converge {where}."
                return f"The calculation failed {where}: {error}"
    return f"The calculation did not finish{of}."


def _where(case):
    return {"case": case["scenario"], "load_multiplier": case["load_multiplier"]}


def summary(result, net):
    """holds, the verdict of each case, and the worst values over all cases with the element they occur at."""
    ok = result["status"] == "ok"
    out = {"holds": ok and result["summary"]["robustness"] == HOLDS, "robustness": result["summary"]["robustness"],
           "cases": [{**_where(c), "label": net.labels.get(c["scenario"], c["scenario"]),
                      "holds": c["proposed"]["within_limits"] if ok else None} for c in result["cases"]],
           **{k: None for k in WORST_KEYS}, "unresolved": not ok, "reason": reason(result, net)}
    if not ok:
        return out

    def values(table, field, keep=lambda item: True):
        return [(item[field], item["id"], c) for c in result["cases"] for item in c["proposed"][table] if keep(item)]

    def at(entry):
        value, element, case = entry
        return {"value": value, "element": element, **_where(case)}

    buses = values("buses", "vm_pu", lambda b: b["id"] in net.lv)
    lines, trafos = values("lines", "loading_percent"), values("transformers", "loading_percent")
    value = lambda entry: entry[0]
    out["vmin"], out["vmax"] = at(min(buses, key=value)), at(max(buses, key=value))
    out["max_line_loading"] = at(max(lines, key=value)) if lines else None
    out["transformer_loading"] = at(max(trafos, key=value)) if trafos else None
    case = min(result["cases"], key=lambda c: c["proposed"]["controlling_constraint"]["normalized_margin"])
    c = case["proposed"]["controlling_constraint"]
    out["binding"] = {k: c[k] for k in ("kind", "element", "value", "limit", "unit", "margin", "normalized_margin")} \
        | _where(case)
    return out


def compact_cases(result):
    """Per case key (as batch._key) the case's bus voltages, cable and transformer loading (as batch._compact), so a
    client can colour every home and cable; empty when the calculation did not finish."""
    if result["status"] != "ok":
        return {}
    return {batch._key(c): batch._compact(c["proposed"]) for c in result["cases"]}


def _failed(why=None):
    """The one problem of a study that did not finish: why, so the grid could not be checked."""
    text = f"{why} So the grid could not be checked." if why else "The calculation did not finish, so the grid could not be checked."
    return [{"kind": "calculation_failed", "status": None, "element": None, "value": None, "limit": None, "text": text}]


def problems(result, net=None):
    """The worst violation of each element over all cases, worst first, with unrounded values (as planner._problems)."""
    if result["status"] != "ok":
        return _failed(reason(result, net) if net is not None else None)
    worst = {}
    for case in result["cases"]:
        for v in case["proposed"]["violations"]:
            key = (v["kind"], v["element"])
            if key not in worst or v["normalized_margin"] < worst[key][0]["normalized_margin"]:
                worst[key] = (v, case)
    return [{"kind": v["kind"], "element": v["element"], "value": v["value"], "limit": v["limit"], "margin": v["margin"],
             **_where(case), "text": planner._sentence(v)}
            for v, case in sorted(worst.values(), key=lambda p: p[0]["normalized_margin"])]


def _with(repairs, added):
    """The repairs with the added measures on top; a transformer size replaces the one in the repairs."""
    if any(m.kind == "transformer_size" for m in added):
        repairs = [m for m in repairs if m.kind != "transformer_size"]
    return list(repairs) + list(added)


def _cost(net, measures, costs):
    total = 0.0
    for m in measures:
        try:
            total += planner._total(planner.measure_cost(net, m, costs)[1])
        except ValueError:
            return None
    return round(total, 2)


def _cable_target(net, found):
    """The bus a second cable from the station runs to: the worst voltage bus, else the far end of the worst cable."""
    voltage = next((p for p in found if p["kind"] in ("voltage_low", "voltage_high")), None)
    if voltage is not None:
        bus = voltage["element"]
    else:
        cable = next((p for p in found if p["kind"] == "line_loading"), None)
        if cable is None:
            return None
        _, info = tree(net)
        fed = {str(net.line.at[i["line"], "name"]): str(net.bus.at[b, "name"]) for b, i in info.items() if i["line"] is not None}
        bus = fed.get(cable["element"])
    return bus if bus is not None and re.match(CABLE_END, bus) else None


def _candidates(net, repairs, found, costs):
    """(key, title, added measures) of each single repair option."""
    out = []
    trafo = net.trafo.iloc[0]
    has_tap = "tap_pos" in net.trafo and trafo.tap_pos == trafo.tap_pos
    if has_tap and not any(m.kind == "tap_step" for m in repairs):
        percent = float(trafo.tap_step_percent)
        for step in (-1, 1):
            if int(trafo.tap_min) <= int(trafo.tap_pos) + step <= int(trafo.tap_max):
                # As in reinforce.options: a step down raises the low-voltage side.
                verb = "raises" if step < 0 else "lowers"
                out.append((f"tap_step:{step:+d}", f"Move the transformer tap one step ({verb} every voltage about {percent:g} %)",
                            [Measure(kind="tap_step", steps=step)]))
    sizes = [m.sn_kva for m in repairs if m.kind == "transformer_size"]
    current = sizes[0] if sizes else float(trafo.sn_mva) * 1000
    for kva in reinforce.STANDARD_KVA:
        # As in reinforce.options: no swap is offered where the catalogue has no unit for the station's voltage ratio.
        if kva > current + 1e-6 and costs[f"transformer_{kva}_kva_eur"] is not None and engine.catalogue_covers(net, kva):
            out.append((f"transformer_size:{kva}", f"Replace the transformer with a {kva} kVA unit",
                        [Measure(kind="transformer_size", sn_kva=kva)]))
    bus = _cable_target(net, found)
    # A bus the repairs already run a second cable to is not offered again.
    if bus is not None and not any(m.kind == "parallel_cable" and m.to_bus == bus for m in repairs):
        cable = Measure(kind="parallel_cable", to_bus=bus)
        out.append((f"parallel_cable:{bus}", planner.measure_cost(net, cable, costs)[0], [cable]))
    return out


def _option(network_id, assumption, info, repairs, key, title, added, costs):
    result = _zero(network_id, assumption, _with(repairs, added))
    s = summary(result, info)
    binding = s["binding"] or {}
    return {"key": key, "title": title, "measures": _dump(added), "holds": s["holds"],
            **{k: s[k] for k in WORST_KEYS}, "margin": binding.get("margin"),
            "normalized_margin": binding.get("normalized_margin"), "cost_eur": _cost(info.net, added, costs),
            "study_hash": result["provenance"]["study_hash"], "cases": compact_cases(result),
            "unresolved": s["unresolved"], "reason": s["reason"]}


def _order(option):
    cost, margin = option["cost_eur"], option["normalized_margin"]
    return (not option["holds"], cost is None, cost or 0, -(margin if margin is not None else float("-inf")))


def _conflict(measures):
    kinds = [m.kind for m in measures]
    return any(kinds.count(k) > 1 for k in planner.ONE_PER_GRID)


def grid_health(network_id, assumption="default", repairs=()):
    """The grid's problems with zero requests under these repairs and, if it does not hold, repair options on top."""
    repairs = _repairs(repairs)
    load_sweep(network_id, assumption)

    def compute():
        info, costs = _Net(network_id), reinforce.checked_costs()
        base = _zero(network_id, assumption, repairs)
        found = problems(base, info)
        out = {"network_id": network_id, "assumption": assumption, "repairs": _dump(repairs),
               "baseline": summary(base, info), "problems": found, "options": [],
               "study_hash": base["provenance"]["study_hash"], "studies": 1, "cases": compact_cases(base),
               "unresolved": base["status"] != "ok", "reason": reason(base, info)}
        if out["baseline"]["holds"] or base["status"] != "ok":
            return out
        singles = _candidates(info.net, repairs, found, costs)[:MAX_STUDIES - 1]
        options = [_option(network_id, assumption, info, repairs, *single, costs) for single in singles]
        if not any(o["holds"] for o in options):
            by_key = {o["key"]: o for o in options}
            pairs = [(a, b) for a, b in combinations(singles, 2) if not _conflict(a[2] + b[2])]

            def pair_order(pair):
                a, b = by_key[pair[0][0]], by_key[pair[1][0]]
                cost = None if a["cost_eur"] is None or b["cost_eur"] is None else a["cost_eur"] + b["cost_eur"]
                return (cost is None, cost or 0, -((a["normalized_margin"] or 0) + (b["normalized_margin"] or 0)))
            for a, b in sorted(pairs, key=pair_order)[:MAX_STUDIES - 1 - len(options)]:
                options.append(_option(network_id, assumption, info, repairs, f"{a[0]}+{b[0]}",
                                       f"{a[1]}, and {b[1][0].lower()}{b[1][1:]}", a[2] + b[2], costs))
        out["options"], out["studies"] = sorted(options, key=_order), 1 + len(options)
        return out
    return _cached(["health", network_id, assumption, _dump(repairs)], compute)


def zero_check(network_id, assumption="default", repairs=()):
    """The grid with these repairs and zero requests: its summary and problems, without the repair options."""
    repairs = _repairs(repairs)
    load_sweep(network_id, assumption)

    def compute():
        base, info = _zero(network_id, assumption, repairs), _Net(network_id)
        return {"network_id": network_id, "assumption": assumption, "repairs": _dump(repairs),
                "baseline": summary(base, info), "problems": problems(base, info),
                "study_hash": base["provenance"]["study_hash"], "unresolved": base["status"] != "ok",
                "reason": reason(base, info)}
    return _cached(["zero_check", network_id, assumption, _dump(repairs)], compute)


def _device(request, decision):
    """The device a decision connects: reject is 0 kW, limit_power is kw, dim_14a is 4.2 kW for an EV charger."""
    key = (decision or {}).get("key", "as_is")
    if key not in DECISION_KEYS:
        raise ValueError(f"Unknown decision: {key}")
    if key == "reject":
        return planner._at(request, 0)
    if key == "dim_14a":
        if not planner._can_dim(request):
            raise ValueError(f"Dimming under §14a applies only to an EV charger above {planner.DIM_KW:g} kW")
        return planner._dim(request)
    if key == "limit_power":
        kw = decision.get("kw")
        if kw is None or not 0 < kw <= request.p_kw:
            raise ValueError("A power limit needs kw above zero and at most the requested power")
        return planner._at(request, kw)
    return request


def _value(state, kind, element):
    table, field = (("buses", "vm_pu") if kind.startswith("voltage") else
                    ("lines", "loading_percent") if kind == "line_loading" else ("transformers", "loading_percent"))
    return next((item[field] for item in state[table] if item["id"] == element), None)


def status(problem, before):
    """new, worse or existing: problem is a violation of the joint run, before the same element's violation in that
    case of the zero-request study (None if it held there)."""
    if before is None:
        return "new"
    return "worse" if before["margin"] - problem["margin"] > WORSE_BY[problem["kind"]] else "existing"


def delta(joint, base, why=None):
    """Each violated element of the joint run, at its most serious case: new before worse before existing, then the
    lowest margin. Compared case by case with the zero-request study. why: the reason when a study did not finish."""
    if joint["status"] != "ok" or base["status"] != "ok":
        return _failed(why)
    before = {(c["scenario"], c["load_multiplier"]): c["proposed"] for c in base["cases"]}
    worst = {}
    for case in joint["cases"]:
        state = before[(case["scenario"], case["load_multiplier"])]
        held = {(v["kind"], v["element"]): v for v in state["violations"]}
        for v in case["proposed"]["violations"]:
            key = (v["kind"], v["element"])
            entry = {"status": status(v, held.get(key)), "kind": v["kind"], "element": v["element"], "value": v["value"],
                     "baseline_value": _value(state, v["kind"], v["element"]), "limit": v["limit"], "margin": v["margin"],
                     **_where(case), "text": planner._sentence(v)}
            rank = (STATUS_ORDER[entry["status"]], v["normalized_margin"])
            if key not in worst or rank < worst[key][0]:
                worst[key] = (rank, entry)
    return [entry for _, entry in sorted(worst.values(), key=lambda w: w[0])]


def _items(requests):
    if not 1 <= len(requests) <= MAX_REQUESTS:
        raise ValueError(f"A check takes 1 to {MAX_REQUESTS} requests")
    items = [(str(r["id"]), ConnectionRequest.model_validate({k: v for k, v in r.items() if k != "id"})) for r in requests]
    if any(not 1 <= len(rid) <= planner.MAX_ID_LENGTH for rid, _ in items):
        raise ValueError(f"A request id has 1 to {planner.MAX_ID_LENGTH} characters")
    if len({rid for rid, _ in items}) != len(items):
        raise ValueError("Request ids must be unique")
    return items


def caused_by(problem, paths, connected):
    """The ids of the connected requests a problem comes from. connected: [(request id, bus name)] in request order.
    A cable carries the requests downstream of it; a voltage at a home shares the feeder path with the requests whose
    own path shares a line with it; the transformer, and a bus on no feeder (the busbar), carry every request."""
    if problem["kind"] == "calculation_failed":
        return []
    if problem["kind"] == "line_loading":
        return [rid for rid, bus in connected if problem["element"] in paths.get(bus, ())]
    if problem["kind"].startswith("voltage") and paths.get(problem["element"]):
        return [rid for rid, bus in connected if paths[problem["element"]] & paths.get(bus, set())]
    return [rid for rid, _ in connected]


def grid_check(network_id, assumption="default", repairs=(), requests=(), decisions=None):
    """Every request at its decided power with the repairs in one joint study, its problems tagged new, worse or
    existing against the zero-request study with the same repairs. A study that did not finish is unresolved: it never
    holds, and reason says why. Each problem names the connected (not rejected) requests it comes from (caused_by)."""
    repairs, items, decisions = _repairs(repairs), _items(requests), dict(decisions or {})
    load_sweep(network_id, assumption)
    unknown = set(decisions) - {rid for rid, _ in items}
    if unknown:
        raise ValueError(f"A decision names a request that is not in the check: {sorted(unknown)[0]}")
    devices = [_device(request, decisions.get(rid)) for rid, request in items]

    def compute():
        joint, base = _study(network_id, assumption, devices, repairs), _zero(network_id, assumption, repairs)
        info = _Net(network_id)
        why = reason(joint, info) or reason(base, info, " of the grid without requests")
        found = delta(joint, base, why)
        paths = info.paths()
        connected = [(rid, request.bus_id) for rid, request in items if (decisions.get(rid) or {}).get("key") != "reject"]
        for problem in found:
            problem["caused_by"] = caused_by(problem, paths, connected)
        ok = joint["status"] == base["status"] == "ok"
        return {"network_id": network_id, "assumption": assumption,
                "holds_new": ok and not any(p["status"] in ("new", "worse") for p in found),
                "problems": found, "summary": summary(joint, info),
                "study_hash": joint["provenance"]["study_hash"], "cases": compact_cases(joint),
                "unresolved": not ok, "reason": why}
    key = ["check", network_id, assumption, _dump(repairs), [[rid, r.model_dump(mode="json")] for rid, r in items],
           {rid: decisions[rid] for rid in sorted(decisions)}]
    return _cached(key, compute)
