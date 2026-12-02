"""Area planning: requests planned feeder by feeder, then every feeder plan checked together in one engine run."""
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from gridform import planner
from gridform.api import create_app
from gridform.models import ConnectionRequest, Measure
from gridform.network import build_network

FIVE = "five_house_v1"
VILLAGE = "simbench_rural3_v1"           # feeder 1: home_1-24, 2: home_25-45, 5: home_84, 6: home_85-89
CABLE_5 = {"kind": "parallel_cable", "steps": 0, "to_bus": "house_5"}


def ev(bus, kw=11):
    return {"kind": "ev", "bus_id": bus, "p_kw": kw}


def pv(bus, kw=1):
    return {"kind": "pv", "bus_id": bus, "p_kw": kw}


def listed(*requests):
    return [{"id": f"r{n}", "request": r} for n, r in enumerate(requests, 1)]


def standing_in(measures_for=lambda ids: []):
    """A stand-in for planner.solve: each request connected as asked, with the grid measures measures_for(ids) names.

    No engine runs here; only the joint check of solve_area calls the engine.
    """
    calls = []

    def solve(network_id, requests, costs=None, policy="full_power", existing=(), applied=()):
        items = planner._items(requests)
        ids = [rid for rid, _ in items]
        calls.append({"ids": ids, "existing": list(existing), "applied": list(applied)})
        measures = [Measure.model_validate(m) for m in measures_for(ids)]
        priced = planner._priced(SimpleNamespace(net=build_network(network_id)), measures, items, planner.reinforce.COSTS)
        total = planner._total([{"eur": m["cost_eur"]} for m in priced])
        rows = planner._rows_of(items, dict(items), priced, {rid: {"status_alone": "ok"} for rid in ids})
        return {"network_id": network_id, "policy": policy, "requests": rows, "measures": priced, "total_eur": total,
                "one_by_one": {"total_eur": total, "steps": [], "delivered_kw": {rid: r.p_kw for rid, r in items}},
                "comparison": {"like_for_like": True, "one_by_one_unresolved": [], "joint_unresolved": []},
                "saving_eur": 0.0, "holds": True, "unresolved": [], "alternatives": [],
                "search": {"evaluations": 0, "capped": False}, "costs": costs, "assumptions": [], "note": "stand-in"}
    return solve, calls


def test_requests_are_grouped_by_feeder_and_a_long_feeder_is_planned_in_batches(monkeypatch):
    feeder_one = [pv(f"home_{n}") for n in range(1, 14)]                      # 13 requests: batches of 12 and 1
    requests = listed(feeder_one[0], pv("home_25"), *feeder_one[1:7], pv("home_26"), *feeder_one[7:])
    ids_one = [r["id"] for r in requests if r["request"] in feeder_one]
    cable = {"kind": "parallel_cable", "to_bus": "home_1"}
    solve, calls = standing_in(lambda ids: [cable] if ids[0] == ids_one[0] else [])
    monkeypatch.setattr(planner, "solve", solve)
    area = planner.solve_area(VILLAGE, requests)
    assert [c["ids"] for c in calls] == [ids_one[:12], ids_one[12:], ["r2", "r9"]]
    assert calls[0]["existing"] == calls[0]["applied"] == [] and calls[2]["existing"] == calls[2]["applied"] == []
    # The second batch sees the first batch's connected requests and its cable already in the grid.
    assert calls[1]["existing"] == [ConnectionRequest(**r["request"]) for r in requests if r["id"] in ids_one[:12]]
    assert calls[1]["applied"] == [Measure(**cable)]
    assert [(f["feeder"], f["request_ids"]) for f in area["feeders"]] == [(1, ids_one), (2, ["r2", "r9"])]
    assert area["feeders"][0]["plan"]["batches"] == 2 and len(area["feeders"][0]["plan"]["requests"]) == 13
    assert [r["id"] for r in area["requests"]] == [r["id"] for r in requests]
    assert [r["feeder"] for r in area["requests"]][:3] == [1, 2, 1]
    [measure] = area["measures"]
    assert measure["feeder"] == 1 and measure["serves"] == ids_one
    shares = {r["id"]: r["cost_share_eur"] for r in area["requests"]}
    assert shares["r2"] == 0 and shares["r1"] == pytest.approx(measure["cost_eur"] / 13, abs=0.01)
    assert area["joint_check"] == {"holds": True, "problems": [], "problem_count": 0, "fixed_by": None, "runs": 1}
    assert area["holds"] and area["total_eur"] == measure["cost_eur"]
    with pytest.raises(ValueError, match="at most 48"):
        planner.solve_area(VILLAGE, listed(*[pv("home_1")] * 49))
    with pytest.raises(ValueError, match="1 to 120"):
        planner.solve_area(VILLAGE, listed(*[pv("home_1")] * 121))


def test_feeder_plans_that_hold_alone_but_overload_the_transformer_together(monkeypatch):
    # Each 40 kW charger fits on its own feeder; together they load the 400 kVA transformer above 100 %.
    requests = listed(ev("home_84", 40), ev("home_85", 40))
    for alone in requests:
        assert planner.check(VILLAGE, [alone], [{"id": alone["id"], "key": "as_requested"}], [])["holds"]
    solve, calls = standing_in()
    monkeypatch.setattr(planner, "solve", solve)
    area = planner.solve_area(VILLAGE, requests)
    assert [c["ids"] for c in calls] == [["r1"], ["r2"]] and all(f["plan"]["holds"] for f in area["feeders"])
    joint = area["joint_check"]
    assert joint["holds"] and joint["runs"] == 2
    assert joint["problems"][0]["kind"] == "transformer_loading" and joint["problems"][0]["element"] == "transformer_1"
    assert joint["problems"][0]["value"] > joint["problems"][0]["limit"] == 100
    [swap] = area["measures"]
    assert swap["measure"] == {"kind": "transformer_size", "steps": 0, "to_bus": None, "sn_kva": 630}
    assert swap["label"] == planner.JOINT_LABEL and swap["feeder"] == planner.STATION and swap["serves"] == ["r1", "r2"]
    assert joint["fixed_by"] == [swap]
    assert area["holds"] and area["total_eur"] == 18000
    assert [r["cost_share_eur"] for r in area["requests"]] == [9000, 9000]
    assert area["saving_eur"] is None   # one by one per feeder never saw the shared transformer: not comparable
    assert area["comparison"]["like_for_like"] is False and area["comparison"]["reason"] == "joint_fix"

    # Without room for a repair the plan is kept, and the problems are given in sentences.
    monkeypatch.setattr(planner, "MAX_JOINT_RUNS", 1)
    kept = planner.solve_area(VILLAGE, requests)
    assert not kept["holds"] and not kept["joint_check"]["holds"] and kept["joint_check"]["fixed_by"] is None
    assert kept["measures"] == [] and kept["total_eur"] == 0 and kept["saving_eur"] is None
    text = kept["joint_check"]["problems"][0]["text"]
    assert text.startswith("The transformer transformer_1 is loaded to") and text in kept["note"]
    assert kept["note"].startswith("The feeder plans do not hold together")


def test_tap_steps_and_transformer_swaps_of_two_feeder_plans_merge_into_one_station_measure(monkeypatch):
    requests = listed(ev("home_84"), ev("home_85"))
    chosen = {"r1": [{"kind": "tap_step", "steps": -1}, {"kind": "transformer_size", "sn_kva": 630}],
              "r2": [{"kind": "tap_step", "steps": 1}, {"kind": "transformer_size", "sn_kva": 800}]}
    solve, _ = standing_in(lambda ids: chosen[ids[0]])
    monkeypatch.setattr(planner, "solve", solve)
    area = planner.solve_area(VILLAGE, requests)
    assert [len(f["plan"]["measures"]) for f in area["feeders"]] == [2, 2]
    assert [m["measure"]["kind"] for m in area["measures"]] == ["tap_step", "transformer_size"]
    tap, swap = area["measures"]
    assert tap["measure"]["steps"] == -1 and swap["measure"]["sn_kva"] == 800      # first feeder's tap, largest size
    assert all(m["feeder"] == planner.STATION and m["chosen_by"] == [5, 6] and m["serves"] == ["r1", "r2"]
               for m in area["measures"])
    assert area["total_eur"] == 300 + 22000                                         # each costed once
    assert [r["cost_share_eur"] for r in area["requests"]] == [11150, 11150]
    assert area["joint_check"]["holds"] and area["joint_check"]["fixed_by"] is None and area["holds"]
    assert any("Station measures are merged" in a for a in area["assumptions"])


def test_solve_takes_earlier_requests_and_measures_as_part_of_the_grid():
    # Alone, a charger at house 4 fails (test_planner's street); with the cable to house 5 in place it fits.
    cabled = planner.solve(FIVE, listed(ev("house_4")), applied=[CABLE_5])
    assert cabled["holds"] and cabled["measures"] == [] and cabled["total_eur"] == 0
    assert cabled["requests"][0]["status_alone"] == "ok" and cabled["requests"][0]["decision"]["key"] == "as_requested"
    crowded = planner.solve(FIVE, listed(ev("house_4")), applied=[CABLE_5], existing=[ev("house_5", 22), ev("house_3", 22)])
    assert crowded["requests"][0]["status_alone"] == "fails"


def test_area_route(tmp_path):
    client = TestClient(create_app(tmp_path / "s.sqlite3"))
    too_many = client.post("/api/plan/solve-area", json={"network_id": VILLAGE, "requests": listed(*[pv("home_1")] * 121)})
    assert too_many.status_code == 422 and too_many.json()["error"]["code"] == "invalid_input"
    ok = client.post("/api/plan/solve-area", json={"network_id": FIVE, "requests": listed(pv("house_5", 20))})
    assert ok.status_code == 200, ok.text
    body = ok.json()
    assert body["holds"] and body["joint_check"]["holds"] and [f["feeder"] for f in body["feeders"]] == [1]
    assert body["requests"][0]["feeder"] == 1 and body["requests"][0]["decision"]["key"] == "as_requested"


def test_check_takes_a_whole_area_and_names_what_breaks(tmp_path):
    # 13 requests on three feeders: more than one plan of MAX_REQUESTS, as the Plan step sends after a changed decision.
    requests = listed(ev("home_84", 40), ev("home_85", 40), *[ev(f"home_{n}", 2) for n in range(25, 36)])
    assert len(requests) > planner.MAX_REQUESTS
    decisions = [{"id": r["id"], "key": "as_requested"} for r in requests]
    bare = planner.check(VILLAGE, requests, decisions, [])
    assert not bare["holds"] and bare["problem_count"] >= 1
    loading = [p for p in bare["problems"] if p["kind"] == "transformer_loading"]
    assert loading and loading[0]["text"].startswith("The transformer transformer_1 is loaded to")
    swap = {"kind": "transformer_size", "sn_kva": 630}
    fixed = planner.check(VILLAGE, requests, decisions, [swap])
    assert fixed["holds"] and fixed["problems"] == [] and fixed["problem_count"] == 0
    client = TestClient(create_app(tmp_path / "s.sqlite3"))
    route = client.post("/api/plan/check", json={"network_id": VILLAGE, "requests": requests, "decisions": decisions,
                                                 "measures": [swap]})
    assert route.status_code == 200, route.text
    assert route.json()["holds"] and route.json()["problems"] == []
