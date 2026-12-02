"""Joint planning: one plan for all requests, compared with handling them one by one in arrival order."""
import pytest

from gridform import planner, reinforce
from gridform.models import Measure, StudyInput
from gridform.network import build_network

FIVE = "five_house_v1"
CABLE_5 = {"kind": "parallel_cable", "steps": 0, "to_bus": "house_5"}


def ev(bus, kw=11):
    return {"kind": "ev", "bus_id": bus, "p_kw": kw}


def listed(*requests):
    return [{"id": f"r{n}", "request": r} for n, r in enumerate(requests, 1)]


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


def test_twelve_requests_that_each_need_a_measure_stop_at_the_measure_limit(monkeypatch):
    monkeypatch.setattr(reinforce, "options", offering(lambda r: Measure(kind="parallel_cable", to_bus=r.bus_id)))
    requests = listed(*[ev(f"house_{n % 5 + 1}", 22) for n in range(12)])
    plan = planner.solve(FIVE, requests)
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


def test_a_plan_swaps_the_transformer_once(monkeypatch):
    sizes = iter((400, 630))
    monkeypatch.setattr(reinforce, "options", offering(lambda r: Measure(kind="transformer_size", sn_kva=next(sizes))))
    requests = listed(ev("house_1", 22), ev("house_2", 22))
    plan = planner.solve(FIVE, requests)
    assert [s["key"] for s in plan["one_by_one"]["steps"]] == ["transformer_size", "transformer_size"]
    kinds = [m["measure"]["kind"] for m in plan["measures"]]
    assert kinds.count("transformer_size") <= 1
    for measures in [[m["measure"] for m in plan["measures"]]] + [a["measures"] for a in plan["alternatives"]]:
        assert [m["kind"] for m in measures].count("transformer_size") <= 1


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


def test_a_solved_plan_that_delivers_less_power_is_no_saving(monkeypatch):
    """The solve's own comparison follows the same rule: a found plan that limits a request is not like for like."""
    def limited(grid, items, pool, policy, bound):
        return [{"picks": (), "cost_eur": 0.0, "measures": [], "devices": [planner._at(r, 0.1) for _, r in items]}], \
            {"evaluations": 0, "capped": False, "stopped_by": "exhausted", "candidates": 0, "max_evaluations": 0}
    monkeypatch.setattr(planner, "_search", limited)
    plan = planner.solve(FIVE, listed(ev("house_4"), ev("house_5")), policy="allow_limits")
    assert plan["total_eur"] == 0 and plan["comparison"]["like_for_like"] is False and plan["saving_eur"] is None
    assert plan["one_by_one"]["delivered_kw"]["r2"] == 11      # one by one limits r1 a little, r2 not at all
