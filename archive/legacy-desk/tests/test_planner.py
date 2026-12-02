"""Joint planning: one plan for all requests, compared with handling them one by one in arrival order."""
import pytest
from fastapi.testclient import TestClient

from gridform import planner, reinforce
from gridform.api import create_app
from gridform.models import Measure, StudyInput
from gridform.network import build_network

FIVE = "five_house_v1"
CABLE_5 = {"kind": "parallel_cable", "steps": 0, "to_bus": "house_5"}


def ev(bus, kw=11):
    return {"kind": "ev", "bus_id": bus, "p_kw": kw}


def listed(*requests):
    return [{"id": f"r{n}", "request": r} for n, r in enumerate(requests, 1)]


def as_planned(plan):
    return [{"id": r["id"], "key": r["decision"]["key"], "delivered_kw": r["decision"]["delivered_kw"]} for r in plan["requests"]]


@pytest.fixture(scope="module")
def street():
    """Two 11 kW chargers on the same feeder; each fails, and one cable to the far house serves both."""
    return planner.solve(FIVE, listed(ev("house_4"), ev("house_5")))


@pytest.fixture(scope="module")
def first_house():
    return {policy: planner.solve(FIVE, listed(ev("house_1")), policy=policy) for policy in ("full_power", "allow_dimming")}


def test_joint_plan_holds_for_every_request_together(street):
    assert street["holds"] and street["unresolved"] == []
    assert [r["status_alone"] for r in street["requests"]] == ["fails", "fails"]
    assert all(r["decision"]["key"] == "as_requested" and r["decision"]["grants_full_power"] for r in street["requests"])
    assert not street["search"]["capped"] and street["search"]["evaluations"] <= planner.MAX_EVALUATIONS
    assert "within the search limit" not in street["note"]
    checked = planner.check(FIVE, listed(ev("house_4"), ev("house_5")), as_planned(street), [m["measure"] for m in street["measures"]])
    assert checked["holds"] and [r["status"] for r in checked["requests"]] == ["ok", "ok"]
    assert checked["total_eur"] == street["total_eur"]


def test_one_cable_shared_by_two_requests_is_costed_once(street):
    _, rows = planner.measure_cost(build_network(FIVE), Measure(**CABLE_5), reinforce.COSTS)
    cable = sum(r["eur"] for r in rows)
    one_by_one = street["one_by_one"]
    assert [s["key"] for s in one_by_one["steps"]] == ["parallel_cable", "parallel_cable"]
    assert one_by_one["total_eur"] == sum(s["cost_eur"] for s in one_by_one["steps"]) > cable
    assert [m["measure"] for m in street["measures"]] == [CABLE_5]
    assert street["measures"][0]["serves"] == ["r1", "r2"]
    assert street["total_eur"] == street["measures"][0]["cost_eur"] == cable
    assert street["total_eur"] <= one_by_one["total_eur"]
    assert street["saving_eur"] == round(one_by_one["total_eur"] - cable, 2)
    assert [r["cost_share_eur"] for r in street["requests"]] == [cable / 2, cable / 2]
    assert any("split equally" in a for a in street["assumptions"])
    assert street["alternatives"][0]["source"] == "one_by_one"
    assert street["alternatives"][0]["total_eur"] == one_by_one["total_eur"]


def test_check_reports_an_edit_that_breaks_the_plan(street):
    requests = listed(ev("house_4"), ev("house_5"))
    bare = planner.check(FIVE, requests, as_planned(street), [])
    assert not bare["holds"] and [r["status"] for r in bare["requests"]] == ["fails", "fails"]
    assert bare["total_eur"] == 0 and bare["binding"] is not None
    with pytest.raises(ValueError):
        planner.check(FIVE, requests, as_planned(street)[:1], [])
    with pytest.raises(ValueError):
        planner.check(FIVE, listed({"kind": "pv", "bus_id": "house_4", "p_kw": 11}), [{"id": "r1", "key": "dim_14a"}], [])


def test_policy_decides_whether_free_dimming_replaces_a_cable(first_house):
    full, dimming = first_house["full_power"], first_house["allow_dimming"]
    assert full["holds"] and dimming["holds"]
    assert full["total_eur"] > dimming["total_eur"] == 0
    assert full["requests"][0]["decision"]["key"] == "as_requested"
    assert full["requests"][0]["decision"]["who_pays"] == "grid operator"
    dimmed = dimming["requests"][0]["decision"]
    assert dimmed["key"] == "dim_14a" and dimmed["delivered_kw"] == 4.2 and dimmed["who_pays"] == "customer"
    assert dimming["measures"] == [] and dimming["policy"] == "allow_dimming"


def test_capped_search_is_reported_and_falls_back_to_one_by_one(monkeypatch, first_house):
    monkeypatch.setattr(planner, "MAX_EVALUATIONS", 0)
    capped = planner.solve(FIVE, listed(ev("house_1")))
    assert capped["search"]["capped"] and capped["search"]["evaluations"] == 0
    assert "best plan found within the search limit" in capped["note"].lower()
    assert capped["total_eur"] == capped["one_by_one"]["total_eur"] == first_house["full_power"]["total_eur"]
    assert capped["holds"]


def test_sensitivity_flips_between_a_cable_plan_and_a_transformer_plan():
    cable = {"item": planner.CABLE_ITEM, "quantity": 100, "unit": "m", "unit_cost_eur": 120, "eur": 12000}
    swap = {"item": planner.TRAFO_ITEM.format(400), "quantity": 1, "unit": "unit", "unit_cost_eur": 14000, "eur": 14000}
    plan = {"measures": [{"measure": {"kind": "parallel_cable", "to_bus": "home_9"}, "cost_breakdown": [cable]}],
            "alternatives": [{"measures": [{"kind": "transformer_size", "sn_kva": 400}], "total_eur": 14000,
                              "cost_breakdown": [swap]}]}
    out = planner.sensitivity(plan)
    assert len(out["cells"]) == 9 and out["robust"] is False and out["compared"] == 2 and "reason" not in out
    winners = {(c["cable_factor"], c["transformer_factor"]): c["plan"] for c in out["cells"]}
    assert winners[(1.0, 1.0)] == 0 and winners[(1.3, 1.0)] == 1 and winners[(1.0, 0.7)] == 1
    cable_flip = next(f for f in out["flips"] if f["price"] == "cable")
    assert cable_flip["to_plan"] == 1 and cable_flip["cable_eur_per_m"] == pytest.approx(140)
    transformer_flip = next(f for f in out["flips"] if f["price"] == "transformer")
    assert transformer_flip["factor"] == pytest.approx(12000 / 14000, abs=1e-4)


def test_sensitivity_of_a_cable_only_choice_is_robust(street):
    out = planner.sensitivity(street)
    assert len(out["cells"]) == 9 and out["robust"] is True and out["flips"] == []
    assert all(c["measures"] == [CABLE_5] for c in out["cells"])


def test_plan_routes(tmp_path):
    client = TestClient(create_app(tmp_path / "s.sqlite3"))
    pv = {"kind": "pv", "bus_id": "house_5", "p_kw": 20}
    too_many = client.post("/api/plan/solve", json={"network_id": FIVE, "requests": listed(*[pv] * 13)})
    assert too_many.status_code == 422 and too_many.json()["error"]["code"] == "invalid_input"
    unknown = client.post("/api/plan/solve", json={"network_id": "nowhere_v1", "requests": listed(pv)})
    assert unknown.status_code == 422
    ok = client.post("/api/plan/solve", json={"network_id": FIVE, "requests": listed(pv)})
    assert ok.status_code == 200
    assert ok.json()["holds"] and ok.json()["total_eur"] == 0 and ok.json()["requests"][0]["status_alone"] == "ok"
    checked = client.post("/api/plan/check", json={"network_id": FIVE, "requests": listed(pv),
                                                   "decisions": [{"id": "r1", "key": "as_requested"}]})
    assert checked.status_code == 200 and checked.json()["holds"]
    bad = client.post("/api/plan/check", json={"network_id": FIVE, "requests": listed(pv),
                                               "decisions": [{"id": "r1", "key": "dim_14a"}]})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "unsupported_study"
    cells = client.post("/api/plan/sensitivity", json={"network_id": FIVE, "requests": listed(pv)})
    assert cells.status_code == 200 and len(cells.json()["cells"]) == 9
    assert cells.json()["compared"] == 1 and cells.json()["robust"] is None    # one plan: nothing to compare
    assert cells.json()["reason"] == "no alternative plan to compare"


def offering(*new, also=None):
    """A stand-in for reinforce.options that offers each request one more grid measure that holds.

    It builds the StudyInput a real options run would, so a plan above the study's measure limit fails here as it
    does there. new[n] makes the n-th request's measure, also an optional dearer second one; the engine still
    decides every joint verdict.
    """
    calls = []

    def options(network_id, request, existing=(), applied=(), costs=None, **_):
        measure = new[len(calls) % len(new)](request)
        calls.append(request)
        measures = tuple(Measure.model_validate(m) for m in applied) + (measure,)
        StudyInput(network_id=network_id, request=request, existing=tuple(existing), measures=measures)
        def option(measures, eur):
            return {"key": measures[-1].kind, "title": "Stand-in measure", "holds": True, "grants_full_power": True,
                    "delivered_kw": request.p_kw, "cost_eur": eur, "measures": [m.model_dump(mode="json") for m in measures]}
        offered = [option(measures, 1000.0)] + ([option(measures[:-1] + (also(request),), 2000.0)] if also else [])
        return {"original": {"robustness": "fails"}, "request_fits_already": False, "options": offered}
    return options


def test_twelve_requests_that_each_need_a_measure_stop_at_the_measure_limit(monkeypatch, tmp_path):
    monkeypatch.setattr(reinforce, "options", offering(lambda r: Measure(kind="parallel_cable", to_bus=r.bus_id)))
    requests = listed(*[ev(f"house_{n % 5 + 1}", 22) for n in range(12)])
    client = TestClient(create_app(tmp_path / "s.sqlite3"))
    response = client.post("/api/plan/solve", json={"network_id": FIVE, "requests": requests})
    assert response.status_code == 200, response.text
    plan = response.json()
    steps = plan["one_by_one"]["steps"]
    assert [s["key"] for s in steps[:planner.MAX_MEASURES]] == ["parallel_cable"] * planner.MAX_MEASURES
    assert [s.get("reason") for s in steps[planner.MAX_MEASURES:]] == [planner.MEASURE_LIMIT] * 4
    assert len(plan["measures"]) <= planner.MAX_MEASURES
    late = {r["id"]: r["decision"] for r in plan["requests"][planner.MAX_MEASURES:]}
    assert all(d["key"] == "unresolved" and d["reason"] == planner.MEASURE_LIMIT for d in late.values())
    assert plan["comparison"]["one_by_one_unresolved"] == list(late)
    assert any("at most 8 grid measures" in a for a in plan["assumptions"])


def test_search_never_builds_a_set_above_the_measure_limit():
    sizes = [len(picks) for _, picks in planner._subsets([1.0] * 12)]
    assert max(sizes) == planner.MAX_MEASURES and len(sizes) == 2 ** 12 - 299   # C(12, 9..12) = 299 sets left out


def test_a_plan_swaps_the_transformer_once_and_check_accepts_every_plan_solve_returns(monkeypatch):
    sizes = iter((400, 630))
    monkeypatch.setattr(reinforce, "options", offering(lambda r: Measure(kind="transformer_size", sn_kva=next(sizes))))
    requests = listed(ev("house_1", 22), ev("house_2", 22))
    plan = planner.solve(FIVE, requests)
    assert [s["key"] for s in plan["one_by_one"]["steps"]] == ["transformer_size", "transformer_size"]
    kinds = [m["measure"]["kind"] for m in plan["measures"]]
    assert kinds.count("transformer_size") <= 1
    for measures in [[m["measure"] for m in plan["measures"]]] + [a["measures"] for a in plan["alternatives"]]:
        assert [m["kind"] for m in measures].count("transformer_size") <= 1
        planner.check(FIVE, requests, as_planned(plan), measures)     # raises ValueError on a conflicting plan


def test_cost_is_shared_only_by_connected_requests():
    requests = listed(ev("house_4"), ev("house_5"))
    _, rows = planner.measure_cost(build_network(FIVE), Measure(**CABLE_5), reinforce.COSTS)
    cable = sum(r["eur"] for r in rows)
    one = planner.check(FIVE, requests, [{"id": "r1", "key": "as_requested"}, {"id": "r2", "key": "reject"}], [CABLE_5])
    assert one["measures"][0]["serves"] == ["r1"] and "note" not in one["measures"][0]
    assert [r["cost_share_eur"] for r in one["requests"]] == [cable, 0]
    assert one["requests"][1]["decision"]["key"] == "reject" and one["total_eur"] == cable
    none = planner.check(FIVE, requests, [{"id": "r1", "key": "reject"}, {"id": "r2", "key": "unresolved"}], [CABLE_5])
    assert none["measures"][0]["serves"] == [] and none["measures"][0]["note"] == planner.NOT_CONNECTED
    assert [r["cost_share_eur"] for r in none["requests"]] == [0, 0] and none["total_eur"] == cable
    assert any("pays no share" in a for a in none["assumptions"])


def test_comparison_says_whether_the_saving_is_like_for_like(street, monkeypatch):
    assert street["comparison"] == {"like_for_like": True, "one_by_one_unresolved": [], "joint_unresolved": []}
    assert isinstance(street["saving_eur"], float)
    # One by one takes the cable to house 4 and then stops at a one-measure limit, so the second request stays open
    # there; the joint plan picks the cable to house 5 instead, which serves both.
    monkeypatch.setattr(planner, "MAX_MEASURES", 1)
    monkeypatch.setattr(reinforce, "options", offering(lambda r: Measure(kind="parallel_cable", to_bus="house_4"),
                                                       also=lambda r: Measure(**CABLE_5)))
    apart = planner.solve(FIVE, listed(ev("house_4"), ev("house_5")))
    assert apart["comparison"]["one_by_one_unresolved"] == ["r2"]
    assert apart["comparison"]["joint_unresolved"] == [] and apart["holds"]
    assert apart["comparison"]["like_for_like"] is False and apart["saving_eur"] is None


def test_check_rejects_a_request_id_given_twice(tmp_path):
    client = TestClient(create_app(tmp_path / "s.sqlite3"))
    pv = {"kind": "pv", "bus_id": "house_5", "p_kw": 20}
    twice = client.post("/api/plan/check", json={"network_id": FIVE, "requests": listed(pv, pv),
                                                 "decisions": [{"id": "r1", "key": "as_requested"}] * 2
                                                 + [{"id": "r2", "key": "as_requested"}]})
    assert twice.status_code == 422 and "twice" in twice.json()["error"]["message"]


def test_check_compares_an_edited_plan_with_one_by_one_only_like_for_like(street, tmp_path):
    """The saving of an edited plan is one by one minus its total, and only when both connect the same requests."""
    requests, measures = listed(ev("house_4"), ev("house_5")), [m["measure"] for m in street["measures"]]
    walk = {"total_eur": street["one_by_one"]["total_eur"], "unresolved": [], "delivered_kw": street["one_by_one"]["delivered_kw"]}
    same = planner.check(FIVE, requests, as_planned(street), measures, one_by_one=walk)
    assert same["comparison"]["like_for_like"] and same["comparison"]["reason"] is None
    assert same["saving_eur"] == street["saving_eur"] and same["one_by_one_total_eur"] == walk["total_eur"]
    # Rejecting r2 makes the plan cheaper than one by one, but one by one connects r2: no saving, the reason instead.
    rejected = planner.check(FIVE, requests, [{"id": "r1", "key": "as_requested"}, {"id": "r2", "key": "reject"}],
                             [{"kind": "parallel_cable", "steps": 0, "to_bus": "house_4"}], one_by_one=walk)
    assert rejected["total_eur"] < walk["total_eur"] and rejected["saving_eur"] is None
    assert rejected["comparison"] == {"like_for_like": False, "reason": "different_requests", "one_by_one_unresolved": [],
                                      "joint_unresolved": ["r2"], "plan_rejects": ["r2"], "plan_leaves": [], "one_by_one_leaves": [],
                                      "plan_less_power": [], "plan_more_power": []}
    # A plan that does not hold is not comparable either; nor is one where all feeders needed a joint fix.
    bare = planner.check(FIVE, requests, as_planned(street), [], one_by_one=walk)
    assert not bare["holds"] and bare["comparison"]["reason"] == "does_not_hold" and bare["saving_eur"] is None
    assert planner.compare(same["requests"], True, same["total_eur"], {**walk, "joint_fix": True})[0]["reason"] == "joint_fix"
    assert "comparison" not in planner.check(FIVE, requests, as_planned(street), measures)
    # The route takes the walk in the body.
    client = TestClient(create_app(tmp_path / "s.sqlite3"))
    r = client.post("/api/plan/check", json={"network_id": FIVE, "requests": requests, "decisions": as_planned(street),
                                              "measures": measures, "one_by_one": walk})
    assert r.status_code == 200 and r.json()["saving_eur"] == street["saving_eur"]


def test_a_plan_that_delivers_less_power_is_no_saving(street, tmp_path):
    """Every request limited to 0.1 kW holds without any measure and costs nothing, but it is not the same result as
    one by one, which connects both at 11 kW: no saving, and the reason names the requests that get less."""
    requests = listed(ev("house_4"), ev("house_5"))
    walk = {"total_eur": street["one_by_one"]["total_eur"], "unresolved": [], "delivered_kw": {"r1": 11, "r2": 11}}
    tiny = [{"id": i, "key": "limit_power", "delivered_kw": 0.1} for i in ("r1", "r2")]
    less = planner.check(FIVE, requests, tiny, [], one_by_one=walk)
    assert less["holds"] and less["total_eur"] == 0 and less["saving_eur"] is None
    assert less["comparison"]["like_for_like"] is False and less["comparison"]["reason"] == "different_power"
    assert less["comparison"]["plan_less_power"] == ["r1", "r2"] and less["comparison"]["plan_more_power"] == []
    # Within 0.05 kW is the same power; without one by one's powers there is nothing to compare them with.
    near = [{"id": r["id"], "key": "limit_power", "delivered_kw": 10.96} for r in street["requests"]]
    measures = [m["measure"] for m in street["measures"]]
    assert planner.check(FIVE, requests, near, measures, one_by_one=walk)["comparison"]["reason"] is None
    unknown = planner.check(FIVE, requests, tiny, [], one_by_one={**walk, "delivered_kw": None})
    assert unknown["comparison"]["reason"] == "power_unknown" and unknown["saving_eur"] is None
    assert street["one_by_one"]["delivered_kw"] == walk["delivered_kw"]      # what the solve hands the check
    client = TestClient(create_app(tmp_path / "s.sqlite3"))
    r = client.post("/api/plan/check", json={"network_id": FIVE, "requests": requests, "decisions": tiny, "one_by_one": walk})
    assert r.status_code == 200 and r.json()["saving_eur"] is None and r.json()["comparison"]["reason"] == "different_power"


def test_a_solved_plan_that_delivers_less_power_is_no_saving(monkeypatch):
    """The solve's own comparison follows the same rule: a found plan that limits a request is not like for like."""
    def limited(grid, items, pool, policy, bound):
        return [{"picks": (), "cost_eur": 0.0, "measures": [], "devices": [planner._at(r, 0.1) for _, r in items]}], \
            {"evaluations": 0, "capped": False, "stopped_by": "exhausted", "candidates": 0, "max_evaluations": 0}
    monkeypatch.setattr(planner, "_search", limited)
    plan = planner.solve(FIVE, listed(ev("house_4"), ev("house_5")), policy="allow_limits")
    assert plan["total_eur"] == 0 and plan["comparison"]["like_for_like"] is False and plan["saving_eur"] is None
    assert plan["one_by_one"]["delivered_kw"]["r2"] == 11      # one by one limits r1 a little, r2 not at all
