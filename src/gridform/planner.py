"""Joint planning: the cheapest set of grid measures under which every request holds together.

The one-by-one baseline walks the requests in arrival order, as a queue would. The joint plan searches
sets of the grid measures those options offered, cheapest set first, and checks every request at once.
Every verdict is an engine run; the costs are planning assumptions.
"""
import heapq
import json
import math

from . import engine, reinforce
from .batch import house_number
from .fixes import DIM_KW, HOLDS
from .models import MAX_MEASURES, ConnectionRequest, Measure, StudyInput, StudyLimits, UncertaintySweep
from .network import build_network, path_lines, study_profile

MAX_REQUESTS = 12
MAX_ID_LENGTH = 40
MAX_EVALUATIONS = 20       # joint engine runs one search may spend (about 0.8 s each); 6 requests on rural3 take about 60 s
MAX_SUBSETS = 5000         # measure sets looked at; most are skipped without a run
MAX_ALTERNATIVES = 5
GRID_KEYS = ("tap_step", "parallel_cable", "parallel_cable_section", "transformer_size")
CUSTOMER_KEYS = {"full_power": (), "allow_dimming": ("dim_14a",),
                 "allow_limits": ("dim_14a", "limit_power", "tap_and_limit")}
ONE_PER_GRID = ("tap_step", "transformer_size")
CABLE_ITEM = "Second cable including civil works"
TAP_ITEM = "Site visit to change the tap"
TRAFO_ITEM = "Transformer swap to {} kVA"
NOTE = "Each plan is its own calculation. Engineering review required; no connection approval."
MEASURE_LIMIT = "measure limit reached"
NO_OPTION = "no option allowed by the policy holds"
NOT_CONNECTED = "serves no connected request"
POWER_TOLERANCE_KW = 0.05   # delivered powers closer than this are the same power


class _Capped(Exception):
    """The search spent its engine runs."""


class _Grid:
    """Joint engine runs on one network, cached for the length of one call.

    existing devices and applied measures are part of the grid in every run: an earlier batch of the same feeder.
    sweep: the load samples (a project's load assumption); None takes the network's default range.
    """

    def __init__(self, network_id, existing=(), applied=(), sweep=None, progress=None, cache=None):
        profile = study_profile(network_id)
        self.network_id, self.net = network_id, build_network(network_id)
        self.limits, self.sweep = StudyLimits(**profile["limits"]), sweep or UncertaintySweep(**profile["sweep"])
        self.cache = {} if cache is None else cache
        self.runs, self.limit, self.progress = 0, None, progress
        self.phase, self.phase_runs, self.phase_limit = "one_by_one", 0, None
        self.existing = tuple(ConnectionRequest.model_validate(d) for d in existing)
        self.applied = tuple(Measure.model_validate(m) for m in applied)

    def begin(self, phase, limit=None):
        """Start a progress phase: its runs count from zero, against limit (None: no fixed limit)."""
        self.phase, self.phase_runs, self.phase_limit = phase, 0, limit

    def ran(self):
        """One engine run done: report it as progress(phase, runs in the phase, the phase's limit)."""
        self.phase_runs += 1
        if self.progress is not None:
            self.progress(self.phase, self.phase_runs, self.phase_limit)

    def assess(self, devices, measures):
        if self.applied:
            measures = _station_merge(list(self.applied) + list(measures))[0]
        measures = tuple(sorted(measures, key=_measure_key))
        devices = self.existing + tuple(devices)
        key = (tuple(devices), measures)
        if key not in self.cache:
            if self.limit is not None and self.runs >= self.limit:
                raise _Capped
            self.runs += 1
            self.cache[key] = engine.assess(StudyInput(
                network_id=self.network_id, request=devices[-1], existing=tuple(devices[:-1]),
                measures=measures, limits=self.limits, uncertainty=self.sweep))
            self.ran()
        return self.cache[key]

    def holds(self, devices, measures):
        return self.assess(devices, measures)["summary"]["robustness"] == HOLDS


def _measure_key(measure):
    return json.dumps(measure.model_dump(mode="json"), sort_keys=True)


def _items(requests, most=MAX_REQUESTS):
    """[(id, ConnectionRequest)] from [{id, request}]. Raises ValueError for a bad list."""
    if not 1 <= len(requests) <= most:
        raise ValueError(f"A plan takes 1 to {most} requests")
    items = [(str(r["id"]), ConnectionRequest.model_validate(r["request"])) for r in requests]
    if any(not 1 <= len(rid) <= MAX_ID_LENGTH for rid, _ in items):
        raise ValueError(f"A request id has 1 to {MAX_ID_LENGTH} characters")
    if len({rid for rid, _ in items}) != len(items):
        raise ValueError("Request ids must be unique")
    return items


def _at(request, kw):
    return request.model_copy(update={"p_kw": kw, "q_kvar": request.q_kvar * kw / max(request.p_kw, 1e-9)})


def _can_dim(request):
    return request.kind == "ev" and request.p_kw > DIM_KW


def _dim(request):
    return request.model_copy(update={"p_kw": DIM_KW, "q_kvar": 0})


def _rows(breakdown):
    return [{"item": item, "quantity": q, "unit": unit, "unit_cost_eur": price, "eur": round(q * price, 2)}
            for item, q, unit, price in breakdown]


def _total(rows):
    return round(sum(r["eur"] for r in rows), 2)


def _cable_lines(net, measure):
    lines = path_lines(net, measure.to_bus)
    return lines[len(path_lines(net, measure.from_bus)):] if measure.from_bus else lines


def measure_cost(net, measure, costs):
    """(title, cost rows) of one grid measure, priced as reinforce.options prices it."""
    if measure.kind == "tap_step":
        return f"Move the transformer tap {measure.steps:+d} step(s)", _rows([(TAP_ITEM, 1, "visit", costs["tap_site_visit_eur"])])
    if measure.kind == "transformer_size":
        price = costs[f"transformer_{measure.sn_kva}_kva_eur"]
        if price is None:
            raise ValueError(f"Set a planning cost for a {measure.sn_kva} kVA transformer to price this plan")
        return f"Replace the transformer with a {measure.sn_kva} kVA unit", _rows([(TRAFO_ITEM.format(measure.sn_kva), 1, "unit", price)])
    if not {measure.to_bus, measure.from_bus or measure.to_bus} <= set(net.bus.name):
        raise ValueError("parallel_cable target is not in the selected network")
    metres = round(float(net.line.length_km.loc[_cable_lines(net, measure)].sum()) * 1000, 1)
    start = f"House {house_number(measure.from_bus)}" if measure.from_bus else "the station"
    return f"Lay a second cable from {start} to House {house_number(measure.to_bus)}", \
        _rows([(CABLE_ITEM, metres, "m", costs["cable_eur_per_m"])])


def _serves(net, measure, items):
    """Ids the measure acts on: those along a cable's route, or every request for the transformer."""
    if measure.kind != "parallel_cable":
        return [rid for rid, _ in items]
    lines = set(_cable_lines(net, measure))
    return [rid for rid, request in items if lines & set(path_lines(net, request.bus_id))]


def _connected(devices):
    """Ids that get power in a plan: neither unresolved nor rejected, and above 0 kW."""
    return {rid for rid, device in devices.items() if device is not None and device.p_kw > 0}


def _kw(devices):
    """id -> delivered kW of a plan's devices, 0 for a request without power."""
    return {rid: round(device.p_kw, 3) if device is not None else 0.0 for rid, device in devices.items()}


def _power_differs(a, b):
    """Ids whose delivered kW differs between two id -> kW maps (a missing id counts as 0 kW)."""
    return [rid for rid in dict.fromkeys([*a, *b]) if abs(a.get(rid, 0) - b.get(rid, 0)) > POWER_TOLERANCE_KW]


def _priced(grid, measures, items, costs, connected=None):
    """Priced measures; each serves only the connected requests it acts on."""
    out = []
    for measure in measures:
        title, rows = measure_cost(grid.net, measure, costs)
        serves = [rid for rid in _serves(grid.net, measure, items) if connected is None or rid in connected]
        out.append({"measure": measure.model_dump(mode="json"), "title": title, "cost_eur": _total(rows),
                    "cost_breakdown": rows, "serves": serves, **({} if serves else {"note": NOT_CONNECTED})})
    return out


def _station_merge(measures):
    """(measures, dropped): each measure once, the first tap step only and one transformer swap, to the largest size.

    Feeder plans share the station, so two tap steps or two transformer swaps in them are one station measure.
    """
    unique = list(dict.fromkeys(measures))
    taps = [m for m in unique if m.kind == "tap_step"]
    sizes = [m for m in unique if m.kind == "transformer_size"]
    keep = set(taps[:1]) | ({max(sizes, key=lambda m: m.sn_kva)} if sizes else set())
    merged = [m for m in unique if m.kind not in ONE_PER_GRID or m in keep]
    return merged, [m for m in unique if m not in merged]


def _one_transformer(measures):
    """The measures with only the last transformer_size kept: a plan swaps the transformer once."""
    sizes = [n for n, m in enumerate(measures) if m.kind == "transformer_size"]
    return [m for n, m in enumerate(measures) if m.kind != "transformer_size" or n == sizes[-1]]


def _allowed(option, policy):
    return option["holds"] and ((option["key"] in GRID_KEYS and option["grants_full_power"])
                                or option["key"] in CUSTOMER_KEYS[policy])


def _at_cap(grid, rid, request, accepted, applied, policy):
    """(device or None, step) for a request once the plan holds MAX_MEASURES grid measures: no further
    grid measure fits in one study, so only the request as asked or a customer action is left."""
    if grid.holds(accepted + [request], applied):
        return request, {"id": rid, "key": "none", "title": "Fits as requested", "cost_eur": 0}
    choices = []
    if "dim_14a" in CUSTOMER_KEYS[policy] and _can_dim(request) and grid.holds(accepted + [_dim(request)], applied):
        choices.append(("dim_14a", f"Allow the operator to dim the charger to {DIM_KW:g} kW (§14a EnWG)", _dim(request)))
    if "limit_power" in CUSTOMER_KEYS[policy]:
        limited = _largest(grid, accepted + [request], len(accepted), applied)
        if limited:
            choices.append(("limit_power", f"Limit the device to {limited[-1].p_kw:g} kW", limited[-1]))
    if choices:
        key, title, device = max(choices, key=lambda c: c[2].p_kw)
        return device, {"id": rid, "key": key, "title": title, "cost_eur": 0}
    return None, {"id": rid, "key": None, "title": f"No further grid measure: the plan already holds {MAX_MEASURES}",
                  "cost_eur": 0, "reason": MEASURE_LIMIT}


def _one_by_one(grid, items, costs, policy):
    """Requests in arrival order, each taking its cheapest holding option allowed by the policy.

    A study takes at most MAX_MEASURES grid measures; once the plan holds that many, a later request
    that would need another one stays unresolved.
    """
    accepted, applied, steps, offered, firsts = [], [], [], [], []
    for rid, request in items:
        if len(grid.applied) + len(applied) >= MAX_MEASURES:
            device, step = _at_cap(grid, rid, request, accepted, applied, policy)
            steps.append(step)
            if device is not None:
                accepted.append(device)
            continue
        before = list(grid.applied) + applied
        run = reinforce.options(grid.network_id, request, existing=list(grid.existing) + accepted, applied=before, costs=costs,
                                sweep=grid.sweep, progress=grid.ran)
        firsts.append(run["original"]["robustness"])
        if run["request_fits_already"]:
            accepted.append(request)
            steps.append({"id": rid, "key": "none", "title": "Fits as requested", "cost_eur": 0})
            continue
        for option in run["options"]:
            offered.extend(Measure.model_validate(m) for m in option["measures"][len(before):])
        choice = next((o for o in run["options"] if _allowed(o, policy)), None)
        if choice is None:
            steps.append({"id": rid, "key": None, "title": "No option allowed by the policy holds", "cost_eur": 0,
                          "reason": NO_OPTION})
            continue
        applied = _one_transformer(applied + [Measure.model_validate(m) for m in choice["measures"][len(before):]])
        kw = choice["delivered_kw"]
        accepted.append(_dim(request) if choice["key"] == "dim_14a" else _at(request, kw))
        steps.append({"id": rid, "key": choice["key"], "title": choice["title"], "cost_eur": choice["cost_eur"]})
    return {"steps": steps, "total_eur": round(sum(s["cost_eur"] for s in steps), 2), "measures": applied,
            "devices": accepted, "unresolved": [s["id"] for s in steps if s["key"] is None],
            "offered": offered, "first_robustness": firsts[0]}


def _pool(grid, offered, items, costs):
    """Distinct grid measures, cheapest first. A measure offered for several requests is one candidate.
    A measure identical to an applied one is no candidate (the rule of reinforce.options)."""
    pool = []
    for measure in dict.fromkeys(offered):
        if measure in grid.applied:
            continue
        title, rows = measure_cost(grid.net, measure, costs)
        # Costed once, however many requests it serves.
        pool.append({"measure": measure, "cost_eur": _total(rows), "serves": _serves(grid.net, measure, items)})
    return sorted(pool, key=lambda p: (p["cost_eur"], _measure_key(p["measure"])))


def _subsets(costs, size=MAX_MEASURES):
    """Index sets of the cost-sorted pool in order of increasing total cost, the empty set first; none above size."""
    heap = [(0.0, ())]
    while heap:
        total, picks = heapq.heappop(heap)
        yield total, picks
        last = picks[-1] if picks else -1
        if last + 1 < len(costs):
            if len(picks) < size:
                heapq.heappush(heap, (total + costs[last + 1], picks + (last + 1,)))
            if picks:
                heapq.heappush(heap, (total - costs[last] + costs[last + 1], picks[:-1] + (last + 1,)))


def _conflicting(measures):
    kinds = [m.kind for m in measures]
    return len(measures) > MAX_MEASURES or any(kinds.count(k) > 1 for k in ONE_PER_GRID)


def _largest(grid, devices, k, measures):
    """Largest power of device k, in 0.1 kW steps above zero, under which all hold; None if none does."""
    def trial(tenths):
        return devices[:k] + [_at(devices[k], tenths / 10)] + devices[k + 1:]
    if not grid.holds(trial(0), measures):
        return None
    low, high = 0, int(math.floor(devices[k].p_kw * 10))
    while high - low > 1:
        middle = (low + high) // 2
        low, high = (middle, high) if grid.holds(trial(middle), measures) else (low, middle)
    return trial(low) if low else None


def _customer_actions(grid, full, measures, policy):
    """Devices at the power each request gets under these measures, or None if the policy cannot make them hold."""
    if grid.holds(full, measures):
        return full
    if policy == "full_power":
        return None
    dimmed = [_dim(r) if _can_dim(r) else r for r in full]
    if dimmed != full and grid.holds(dimmed, measures):
        return dimmed
    if policy != "allow_limits":
        return None
    for k in reversed(range(len(dimmed))):      # the latest request takes a limit first
        limited = _largest(grid, dimmed, k, measures)
        if limited:
            return limited
    return None


def _restore(grid, full, devices, measures):
    """Give each reduced request its full power back, in arrival order, where all still hold."""
    for k, request in enumerate(full):
        trial = devices[:k] + [request] + devices[k + 1:]
        if devices[k] != request and grid.holds(trial, measures):
            devices = trial
    return devices


def _search(grid, items, pool, policy, bound):
    full = [r for _, r in items]
    found, start, stopped = [], grid.runs, "exhausted"
    grid.limit = start + MAX_EVALUATIONS
    grid.begin("search", MAX_EVALUATIONS)
    try:
        for count, (cost, picks) in enumerate(_subsets([p["cost_eur"] for p in pool])):
            if bound is not None and cost >= bound - 1e-6:      # only a cheaper plan can replace one by one
                stopped = "one_by_one_cost"
                break
            if len(found) > MAX_ALTERNATIVES:
                stopped = "alternatives"
                break
            if count >= MAX_SUBSETS:
                raise _Capped
            measures = [pool[i]["measure"] for i in picks]
            if _conflicting(measures) or len(grid.applied) + len(measures) > MAX_MEASURES \
                    or any(set(f["picks"]) <= set(picks) for f in found):
                continue
            devices = _customer_actions(grid, full, measures, policy)
            if devices is not None:
                found.append({"picks": picks, "cost_eur": round(cost, 2), "measures": measures, "devices": devices})
                if len(found) == 1:
                    found[0]["devices"] = _restore(grid, full, devices, measures)
    except _Capped:
        stopped = "cap"
    finally:
        grid.limit = None
    return found, {"evaluations": grid.runs - start, "capped": stopped == "cap" and not found,
                   "stopped_by": stopped, "candidates": len(pool), "max_evaluations": MAX_EVALUATIONS}


def _decision(request, device, served, out=None):
    """out: (key, reason) of a request without a device, key 'unresolved' or 'reject'."""
    if device is None:
        key, reason = out or ("unresolved", NO_OPTION)
        if key == "reject":
            return {"key": "reject", "title": "Rejected", "delivered_kw": 0, "grants_full_power": False, "who_pays": None}
        return {"key": "unresolved", "title": "No allowed option holds", "delivered_kw": 0,
                "grants_full_power": False, "who_pays": None, "reason": reason}
    if device == request:
        return {"key": "as_requested", "title": f"Connect at the requested {request.p_kw:g} kW", "delivered_kw": request.p_kw,
                "grants_full_power": True, "who_pays": "grid operator" if served else None}
    if _can_dim(request) and device == _dim(request):
        return {"key": "dim_14a", "title": f"Allow the operator to dim the charger to {DIM_KW:g} kW (§14a EnWG)",
                "delivered_kw": DIM_KW, "grants_full_power": False, "who_pays": "customer"}
    return {"key": "limit_power", "title": f"Limit the device to {device.p_kw:g} kW", "delivered_kw": device.p_kw,
            "grants_full_power": False, "who_pays": "customer"}


def _rows_of(items, devices, priced, extra=None, out=None):
    """Per-request rows of a plan; devices maps id -> delivered device or None, out id -> (key, reason) for None.

    A measure's serves lists only connected requests, so a request without power has no cost share.
    """
    shares = {rid: 0.0 for rid, _ in items}
    for m in priced:
        for rid in m["serves"]:
            shares[rid] += m["cost_eur"] / len(m["serves"])
    return [{"id": rid, "request": request.model_dump(mode="json"), **(extra or {}).get(rid, {}),
             "decision": _decision(request, devices[rid], any(rid in m["serves"] for m in priced), (out or {}).get(rid)),
             "cost_share_eur": round(shares[rid], 2)} for rid, request in items]


def _assumptions(costs):
    return reinforce._assumptions(costs) + [
        "A grid measure serves every request it acts on: a second cable serves the requests along its route, "
        "a tap step or a transformer swap serves every request. Its cost is split equally among the connected "
        "requests it serves; a request that is unresolved, rejected or gets 0 kW pays no share. A measure that "
        "serves no connected request keeps its cost in the total.",
        f"A plan holds at most {MAX_MEASURES} grid measures and one transformer swap, to its final size; one by one, "
        "a request that would need a further grid measure stays unresolved.",
        "The joint plan only combines measures the one-by-one options offered; dimming and power limits are "
        "customer actions that cost the operator nothing, so the policy says whether they may be used.",
    ]


def _alternative(grid, plan, items, costs, source):
    """plan: measures and devices, one device per request in the order of items."""
    priced = _priced(grid, _one_transformer(plan["measures"]), items, costs)
    devices = dict(zip([rid for rid, _ in items], plan["devices"]))
    decisions = {rid: {k: v for k, v in _decision(request, devices[rid], False).items() if k in ("key", "delivered_kw")}
                 for rid, request in items}
    return {"measures": [m["measure"] for m in priced], "total_eur": _total([{"eur": m["cost_eur"]} for m in priced]),
            "cost_breakdown": [row for m in priced for row in m["cost_breakdown"]], "source": source,
            "decisions": decisions}


def solve(network_id, requests, costs=None, policy="full_power", existing=(), applied=(), sweep=None, progress=None,
          cache=None):
    """Cheapest joint plan for all requests, compared with handling them one by one.

    existing (devices at the power they get) and applied (grid measures) are already in the grid in every run,
    and in no cost or row of the result: solve_area uses them for a feeder's earlier batches.
    sweep: the load samples of every run (a project's load assumption); None takes the network's default range.
    progress: called as progress(phase, runs, limit) after each engine run: phase "one_by_one" (the walk and the
    checks that compare it; limit None, it has no fixed one) or "search" (runs of the capped search, limit
    MAX_EVALUATIONS); runs count within the phase. It may raise to stop the solve.
    cache: a dict of engine runs to share between calls; only for calls with the same network, existing, applied and
    sweep (its keys do not name them). The cap on the search still counts each call's own new runs.
    """
    if policy not in CUSTOMER_KEYS:
        raise ValueError(f"Unknown policy: {policy}")
    items, costs = _items(requests), reinforce.checked_costs(costs)
    grid = _Grid(network_id, existing, applied, sweep, progress, cache)
    walk = _one_by_one(grid, items, costs, policy)
    alone = {rid: (walk["first_robustness"] if n == 0 else grid.assess([r], ())["summary"]["robustness"]) == HOLDS
             for n, (rid, r) in enumerate(items)}
    pool = _pool(grid, walk["offered"], items, costs)
    bound = None if walk["unresolved"] else walk["total_eur"]
    found, search = _search(grid, items, pool, policy, bound)
    baseline_devices = dict(zip([s["id"] for s in walk["steps"] if s["key"] is not None], walk["devices"]))
    baseline_devices = {rid: baseline_devices.get(rid) for rid, _ in items}
    if found:
        best, others = found[0], found[1:]
        devices, measures = dict(zip([rid for rid, _ in items], best["devices"])), best["measures"]
    else:
        others = found
        devices, measures = baseline_devices, walk["measures"]
    connected = _connected(devices)
    priced = _priced(grid, measures, items, costs, connected)
    alternatives = [_alternative(grid, f, items, costs, "search") for f in others]
    if measures != walk["measures"] and not walk["unresolved"]:
        alternatives.append(_alternative(grid, walk, items, costs, "one_by_one"))
    alternatives = sorted(alternatives, key=lambda a: a["total_eur"])[:MAX_ALTERNATIVES]
    unresolved = [rid for rid, _ in items if devices[rid] is None]
    total = _total([{"eur": m["cost_eur"]} for m in priced])
    extra = {rid: {"status_alone": "ok" if alone[rid] else "fails"} for rid, _ in items}
    reasons = {s["id"]: ("unresolved", s["reason"]) for s in walk["steps"] if s["key"] is None}
    # Like for like: the same requests connected, each at the same power; a cheaper plan that delivers less is no saving.
    like = _connected(baseline_devices) == connected and not _power_differs(_kw(baseline_devices), _kw(devices))
    note = ("Best plan found within the search limit; a cheaper plan may exist. " if search["capped"] else
            "The cheapest plan built from the measures the one-by-one options offered. ") + NOTE
    return {"network_id": network_id, "policy": policy, "requests": _rows_of(items, devices, priced, extra, reasons),
            "measures": priced, "total_eur": total,
            "one_by_one": {"total_eur": walk["total_eur"], "steps": walk["steps"], "delivered_kw": _kw(baseline_devices)},
            "comparison": {"like_for_like": like, "one_by_one_unresolved": walk["unresolved"], "joint_unresolved": unresolved},
            "saving_eur": round(walk["total_eur"] - total, 2) if like else None,
            "holds": not unresolved, "unresolved": unresolved,
            "alternatives": alternatives, "search": search, "costs": costs, "assumptions": _assumptions(costs),
            "note": note}


MAX_AREA_REQUESTS = 120
STATION = "station"


def _sentence(v):
    el, value, limit = v["element"], v["value"], v["limit"]
    if v["kind"] == "voltage_low":
        return f"The voltage at {el} falls to {value:.3f} pu, below the limit of {limit:g} pu."
    if v["kind"] == "voltage_high":
        return f"The voltage at {el} rises to {value:.3f} pu, above the limit of {limit:g} pu."
    if v["kind"] == "transformer_loading":
        return f"The transformer {el} is loaded to {value:.1f} %, above the limit of {limit:g} %."
    return f"Cable {el} is loaded to {value:.1f} %, above the limit of {limit:g} %."


def _problems(result):
    """The worst violation of each element over all tested cases, worst first."""
    if result["status"] != "ok":
        return [{"kind": "calculation_failed", "element": None, "value": None, "limit": None,
                 "text": "The joint calculation did not finish, so the feeder plans could not be checked together."}]
    worst = {}
    for case in result["cases"]:
        for v in case["proposed"]["violations"]:
            key = (v["kind"], v["element"])
            if key not in worst or v["normalized_margin"] < worst[key]["normalized_margin"]:
                worst[key] = v
    return [{"kind": v["kind"], "element": v["element"], "value": round(v["value"], 4), "limit": v["limit"],
             "text": _sentence(v)} for v in sorted(worst.values(), key=lambda v: v["normalized_margin"])]


def _area_run(grid, fleet, measures):
    """One engine run of every device with every measure. The study's limits of 50 devices and 8 measures guard
    single requests; here they are passed by on purpose, because the whole area is the point of the run."""
    grid.runs += 1
    return engine.assess(StudyInput.model_construct(
        network_id=grid.network_id, request=fleet[-1], existing=tuple(fleet[:-1]),
        measures=tuple(sorted(measures, key=_measure_key)), limits=grid.limits, uncertainty=grid.sweep))


