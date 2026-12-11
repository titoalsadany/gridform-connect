"""Solve a saved grid project's open requests together, and use one of the plans as a new version.

The decided requests stay as they are: they are in every run at their decided power. The undecided ones go to
planner.solve with the project's repairs and load assumption, under two policies: full_power (group full_service,
every request at its requested power) and allow_limits (group flexible, dimming or power limits allowed). Every plan
the planner returns is checked again with health.grid_check; only a plan whose check holds is offered.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
import hashlib
import json
import logging
from threading import Lock
from types import SimpleNamespace
from uuid import uuid4

from . import health, network, planner, reinforce
from .models import ConnectionRequest, Measure
from .projects import Decision, ProjectState, Repair, Step

SOLVER_VERSION = "project-solve-1"
GROUPS = {"full_power": "full_service", "allow_limits": "flexible"}
DECISION_KEY = {"as_requested": "as_is", "dim_14a": "dim_14a", "limit_power": "limit_power"}
MAX_PENDING, MAX_PENDING_PER_USER, MAX_KEPT = 8, 2, 50
RESTARTED = "Server restarted. Solve again."


def input_hash(state):
    """sha256 of what a solve depends on: the state without its steps and finalized flag, and the solver version."""
    data = state.model_dump(mode="json") if isinstance(state, ProjectState) else dict(state)
    inputs = {k: v for k, v in data.items() if k not in ("steps", "finalized")}
    text = json.dumps({"solver": SOLVER_VERSION, "state": inputs}, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(text.encode()).hexdigest()


def readiness(state, reopen=()):
    """Count the full solve workload without dropping any saved request."""
    unknown = set(reopen) - {r.id for r in state.requests}
    if unknown:
        raise ValueError(f"Unknown request IDs: {', '.join(sorted(unknown))}")
    ids = [r.id for r in state.requests if r.id not in state.decisions or r.id in reopen]
    return {"total": len(state.requests), "open": len(ids), "limit": planner.MAX_REQUESTS,
            "open_ids": ids, "ready": 0 < len(ids) <= planner.MAX_REQUESTS}


def _open(state, reopen=()):
    """(existing devices, [{id, request}] of the undecided requests). A rejected request is left out of existing.

    reopen: ids of decided requests to solve again; they count as undecided and are not in existing."""
    reopen = set(reopen)
    unknown = sorted(reopen - {r.id for r in state.requests})
    if unknown:
        raise ValueError(f"Cannot reopen a request the project does not have: {', '.join(unknown)}")
    existing, open_ = [], []
    for request in state.requests:
        decision = None if request.id in reopen else state.decisions.get(request.id)
        if decision is None:
            open_.append({"id": request.id, "request": request.model_dump(mode="json", exclude={"id"})})
        elif decision.key != "reject":
            existing.append(health._device(request, decision.model_dump(mode="json")))
    if not open_:
        raise ValueError("Every request already has a decision; there is nothing to solve")
    if len(open_) > planner.MAX_REQUESTS:
        raise ValueError(f"Solve at most {planner.MAX_REQUESTS} new requests at a time")
    return existing, open_


def _label(measure):
    if measure.kind == "parallel_cable":
        return f"parallel cable to {measure.to_bus}" + (f" from {measure.from_bus}" if measure.from_bus else "")
    if measure.kind == "tap_step":
        # Same wording as the plan card and the report: a step down on the high-voltage side raises the low-voltage side.
        return (f"transformer tap {-measure.steps} step up (raises voltages)" if measure.steps < 0
                else f"transformer tap {measure.steps} step down (lowers voltages)")
    if measure.kind == "transformer_size":
        return f"{measure.sn_kva} kVA transformer"
    return measure.kind


def _describe(plan):
    measures = [_label(Measure.model_validate(m["measure"])) for m in plan["measures"]]
    what = ", ".join(measures) if measures else "no grid measure"
    if plan["kw_not_delivered"] > 0:
        what += f", {plan['kw_not_delivered']:g} kW not delivered"
    return f"{what} · €{plan['total_eur']:,.0f}"


def _measure_key(measure):
    return json.dumps(measure.model_dump(mode="json"), sort_keys=True)


def _added(state, measures):
    """The indices of the measures a plan adds to the state's repairs; apply_plan and _plan both use this rule.

    A measure identical to a repair, or to an earlier measure of the plan, adds nothing: the grid already has it.
    (engine.apply_measures would lay one more cable for each copy; the planner does not offer a measure the grid
    already has, so a copy here is never a second cable.)"""
    have, out = {_measure_key(r.measure) for r in state.repairs}, []
    for n, measure in enumerate(measures):
        key = _measure_key(measure)
        if key not in have:
            have.add(key)
            out.append(n)
    return out


def _losses(check):
    """The largest total active losses (lines and transformers, kW) over the cases of a check's joint study; None
    when the calculation did not finish."""
    losses = [case["loss"] for case in (check or {}).get("cases", {}).values()]
    return max(losses) if losses else None


def _current_losses(state):
    """_losses of the project's own joint check: its requests at their decisions (undecided ones as requested)."""
    try:
        return _losses(health.grid_check(state.network_id, state.assumption,
                                         [r.measure.model_dump(mode="json") for r in state.repairs],
                                         [r.model_dump(mode="json") for r in state.requests],
                                         {rid: d.model_dump(mode="json") for rid, d in state.decisions.items()}))
    except ValueError:
        return None


def _plan(state, policy, source, measures, decisions, items, net, costs, before_loss_kw=None):
    """A plan from the planner's measures and decisions; decisions maps id -> {key, delivered_kw}.

    The plan holds only the measures apply_plan adds, and its check is the check of the state apply_plan gives."""
    requested = {rid: request.p_kw for rid, request in items}
    devices = {}
    for rid, request in items:
        d = decisions.get(rid) or {"key": "unresolved", "delivered_kw": 0}
        devices[rid] = None if d["key"] not in DECISION_KEY else planner._at(request, d["delivered_kw"])
    measures = [Measure.model_validate(m) for m in measures]
    measures = [measures[n] for n in _added(state, measures)]
    priced = planner._priced(SimpleNamespace(net=net), measures, items, costs, planner._connected(devices))
    out = {"group": GROUPS[policy], "policy": policy, "source": source, "measures": priced,
           "cost_lines": [row for m in priced for row in m["cost_breakdown"]],
           "total_eur": planner._total([{"eur": m["cost_eur"]} for m in priced]),
           "decisions": {rid: {"key": DECISION_KEY.get(decisions[rid]["key"], decisions[rid]["key"]),
                               "kw": decisions[rid]["delivered_kw"] if decisions[rid]["key"] == "limit_power" else None,
                               "delivered_kw": decisions[rid]["delivered_kw"], "requested_kw": requested[rid]}
                         for rid in requested},
           "kw_not_delivered": round(sum(requested[rid] - decisions[rid]["delivered_kw"] for rid in requested), 3),
           "holds": False, "after": None, "before_loss_kw": before_loss_kw}
    out["label"] = _describe(out)
    unresolved = [rid for rid, d in out["decisions"].items() if d["key"] not in health.DECISION_KEYS]
    if unresolved:
        out["reason"] = f"No allowed option holds for {', '.join(unresolved)}"
        return out
    try:
        used = apply_plan(state, out)
        check = health.grid_check(used.network_id, used.assumption,
                                  [r.measure.model_dump(mode="json") for r in used.repairs],
                                  [r.model_dump(mode="json") for r in used.requests],
                                  {rid: d.model_dump(mode="json") for rid, d in used.decisions.items()})
    except ValueError as exc:
        out["reason"] = str(exc)
        return out
    s = check["summary"]
    binding = s["binding"] or {}
    out["after"] = {"holds_new": check["holds_new"],
                    "summary": {"vmin": s["vmin"], "max_line_loading": s["max_line_loading"],
                                "transformer_loading": s["transformer_loading"]},
                    "binding": s["binding"], "margin": binding.get("normalized_margin"),
                    "loss_kw": _losses(check), "study_hash": check["study_hash"]}
    out["holds"] = check["holds_new"]
    if not out["holds"]:
        failed = check["problems"] and check["problems"][0]["kind"] == "calculation_failed"
        out["reason"] = "The calculation did not finish" if failed else \
            "Still has new problems: " + ", ".join(p["element"] for p in check["problems"] if p["status"] in ("new", "worse"))[:200]
    return out


def _order(plan):
    margin = plan["after"]["margin"] if plan["after"] else None
    return (plan["total_eur"], -(margin if margin is not None else float("-inf")))


def solve_state(state, policy, progress=None, reopen=(), cache=None):
    """The plans of one policy for the undecided requests of state (a ProjectState).

    Returns {group, policy, plans (those whose check holds, cheapest first, ties by the larger margin), not_holding,
    tested, search}. progress is called as progress(policy, phase, runs, limit) after each engine run, with phase
    "one_by_one", "search" or "checking_plans" (runs count within the phase; limit is None where there is no fixed
    one); it may raise to stop. reopen: decided requests to solve again. cache: engine runs shared with another
    policy's call on the same state (see planner.solve).
    """
    if policy not in GROUPS:
        raise ValueError(f"Unknown policy: {policy}")
    existing, open_ = _open(state, reopen)
    sweep = health.load_sweep(state.network_id, state.assumption)
    report = None if progress is None else (lambda phase, runs, limit: progress(policy, phase, runs, limit))
    result = planner.solve(state.network_id, open_, policy=policy, existing=existing,
                           applied=[r.measure for r in state.repairs], sweep=sweep, progress=report, cache=cache)
    items = [(r["id"], ConnectionRequest.model_validate(r["request"])) for r in open_]
    net, costs = network.build_network(state.network_id), reinforce.checked_costs(result["costs"])
    candidates = [("best", [m["measure"] for m in result["measures"]],
                   {row["id"]: row["decision"] for row in result["requests"]})]
    candidates += [(a["source"], a["measures"], a["decisions"]) for a in result["alternatives"]]
    plans, seen, before_loss_kw = [], set(), _current_losses(state)
    unique ={json.dumps([sorted(json.dumps(m, sort_keys=True) for m in measures), decisions], sort_keys=True)
              for _, measures, decisions in candidates}
    for source, measures, decisions in candidates:
        key = json.dumps([sorted(json.dumps(m, sort_keys=True) for m in measures), decisions], sort_keys=True)
        if key in seen:
            continue
        seen.add(key)
        plans.append(_plan(state, policy, source, measures, decisions, items, net, costs, before_loss_kw))
        if progress is not None:
            progress(policy, "checking_plans", len(plans), len(unique))
    return {"group": GROUPS[policy], "policy": policy, "plans": sorted((p for p in plans if p["holds"]), key=_order),
            "not_holding": [p for p in plans if not p["holds"]], "tested": len(plans), "search": result["search"]}


def _same_power(a, b):
    kw = lambda plan: {rid: d["delivered_kw"] for rid, d in plan["decisions"].items()}
    return not planner._power_differs(kw(a), kw(b))


def solve_all(state, progress=None, lock=None, reopen=()):
    """Both groups for state. lock (if given) is held for each policy's calculation, not between them.
    The policies share their engine runs (same network, decided requests, repairs and load assumption).
    reopen: decided requests solved again with the undecided ones; apply_plan then overwrites their decisions.

    {feasible: True, full_service, flexible, tested, not_holding} or {feasible: False, tried, tested}. A flexible
    plan that delivers the same power as a full-service plan is left out: it is that plan.
    """
    groups, cache = {}, {}
    for policy in GROUPS:
        with lock or nullcontext():
            groups[GROUPS[policy]] = solve_state(state, policy, progress, reopen, cache)
    full, flexible = groups["full_service"], groups["flexible"]
    flexible_plans = [p for p in flexible["plans"]
                      if p["kw_not_delivered"] > planner.POWER_TOLERANCE_KW and not any(_same_power(p, f) for f in full["plans"])]
    tested = full["tested"] + flexible["tested"]
    not_holding = full["not_holding"] + flexible["not_holding"]
    if not full["plans"] and not flexible_plans:
        return {"feasible": False, "tested": tested,
                "tried": [f"{p['label']}: {p.get('reason', 'does not hold')}" for p in not_holding]}
    return {"feasible": True, "full_service": full["plans"], "flexible": flexible_plans, "tested": tested,
            "not_holding": [{"group": p["group"], "label": p["label"], "reason": p.get("reason")} for p in not_holding],
            "search": {"full_service": full["search"], "flexible": flexible["search"]}}


def apply_plan(state, plan):
    """The state with the plan used: its grid measures as repairs, its decisions, and one 'plan' step.

    A measure the repairs already have is not added again (_added). A transformer size the plan adds replaces the one
    in the repairs. Raises ValueError if the repairs would not fit.
    """
    measures = [Measure.model_validate(m["measure"]) for m in plan["measures"]]
    added = [(measures[n], plan["measures"][n]) for n in _added(state, measures)]
    swap = any(m.kind == "transformer_size" for m, _ in added)
    repairs = [r for r in state.repairs if not (swap and r.measure.kind == "transformer_size")]
    for m, priced in added:
        repairs.append(Repair(measure=m, reason="requests", cost_eur=priced["cost_eur"],
                              for_request=(priced.get("serves") or [None])[0]))
    if len(repairs) > health.MAX_REPAIRS:
        raise ValueError(f"The plan would give the grid more than {health.MAX_REPAIRS} repairs")
    decisions = dict(state.decisions)
    decisions |= {rid: Decision(key=d["key"], kw=d["kw"]) for rid, d in plan["decisions"].items()}
    title = f"Plan used: {plan['label']}"
    note = ("Full service: every request at its requested power." if plan["group"] == "full_service" else
            f"Flexible: {plan['kw_not_delivered']:g} kW not delivered (dimming or power limits).")
    step = Step(n=len(state.steps), kind="plan", title=title[:120], note=note)
    return ProjectState.model_validate({**state.model_dump(), "repairs": [r.model_dump() for r in repairs],
                                        "decisions": {k: v.model_dump() for k, v in decisions.items()},
                                        "steps": [*[s.model_dump() for s in state.steps], step.model_dump()]})


class SolveJobs:
    """In-memory solve jobs, one worker thread; each job holds the calculation lock while it calculates.

    Jobs are lost on restart: a job id this table does not know reads as failed with RESTARTED."""

    def __init__(self, calculation_lock):
        self.lock, self.guard = calculation_lock, Lock()
        self.jobs = {}
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="gridform-solve")

    def submit(self, user_id, project_id, version, state, scope=None, reopen=()):
        """A job id for this project version; the job of the same inputs is reused while it is pending or done.
        scope: the network.upload_scope value the job runs in, so an uploaded network is found.
        reopen: ids of decided requests to solve again (kept on the job record)."""
        reopen = sorted(set(reopen))
        _open(state, reopen)              # refuse before queueing: ValueError for nothing, too much or an unknown id
        digest = input_hash(state)
        with self.guard:
            for job_id, job in self.jobs.items():
                if (job["user"], job["project"], job["input_hash"], job["reopen"]) == (user_id, project_id, digest, reopen) \
                        and job["state"] in ("queued", "running", "done"):
                    return job_id
            pending = [j for j in self.jobs.values() if j["state"] in ("queued", "running")]
            if len(pending) >= MAX_PENDING or sum(j["user"] == user_id for j in pending) >= MAX_PENDING_PER_USER:
                raise OverflowError("The solve queue is full. Wait for one of the current solves to finish.")
            job_id = uuid4().hex
            self.jobs[job_id] = {"user": user_id, "project": project_id, "state": "queued", "version": version,
                                 "input_hash": digest, "reopen": reopen,
                                 "progress": {"policy": "full_power", "phase": "one_by_one", "runs": 0, "limit": None}, "result": None, "error": None}
            finished = [k for k, j in self.jobs.items() if j["state"] not in ("queued", "running")]
            for old in finished[:max(0, len(self.jobs) - MAX_KEPT)]:
                del self.jobs[old]
        self.worker.submit(self._run, job_id, state, scope, reopen)
        return job_id

    def get(self, user_id, project_id, job_id):
        with self.guard:
            job = self.jobs.get(job_id)
            if job is None or (job["user"], job["project"]) != (user_id, project_id):
                return {"state": "failed", "progress": None, "version": None, "input_hash": None, "error": RESTARTED}
            out = {"state": job["state"], "progress": dict(job["progress"]),
                   "version": job["version"], "input_hash": job["input_hash"]}
            if job["state"] == "done":
                out["result"] = job["result"]
            if job["state"] == "failed":
                out["error"] = job["error"]
            return out

    def cancel(self, user_id, project_id, job_id):
        with self.guard:
            job = self.jobs.get(job_id)
            if job is not None and (job["user"], job["project"]) == (user_id, project_id) \
                    and job["state"] in ("queued", "running"):
                job["state"] = "cancelled"
        return self.get(user_id, project_id, job_id)

    def _state(self, job_id):
        with self.guard:
            return self.jobs[job_id]["state"]

    def _set(self, job_id, **changes):
        """Update a job that is still running; a cancelled job keeps its state and drops the result."""
        with self.guard:
            job = self.jobs[job_id]
            if job["state"] == "running":
                job.update(changes)

    def _run(self, job_id, state, scope, reopen=()):
        with self.guard:
            if self.jobs[job_id]["state"] != "queued":
                return
            self.jobs[job_id]["state"] = "running"

        def progress(policy, phase, runs, limit):
            with self.guard:
                job = self.jobs[job_id]
                job["progress"] = {"policy": policy, "phase": phase, "runs": runs, "limit": limit}
                if job["state"] != "running":
                    raise InterruptedError
        token = network.upload_scope.set(scope)
        try:
            result = solve_all(state, progress, self.lock, reopen)
            json.dumps(result, allow_nan=False)
            self._set(job_id, state="done", result=result)
        except InterruptedError:
            return
        except ValueError as exc:
            self._set(job_id, state="failed", error=str(exc))
        except Exception:
            logging.getLogger(__name__).exception("Solve job %s failed", job_id)
            self._set(job_id, state="failed", error="Calculation failed. Review the project's requests and repairs.")
        finally:
            network.upload_scope.reset(token)
