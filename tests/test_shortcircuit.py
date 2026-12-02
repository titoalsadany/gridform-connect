"""IEC 60909 short-circuit check: hand calculation, feeder profile, verdicts and the API."""
import math
from fastapi.testclient import TestClient
import pytest
from gridform import network, shortcircuit
from gridform.api import create_app
from gridform.models import ConnectionRequest, Measure

VILLAGE = network.VILLAGE_ID
EV = ConnectionRequest(kind="ev", bus_id="home_1", p_kw=22)


def far_home(network_id=VILLAGE):
    homes = [b for b in network.topology(network_id)["buses"] if b["kind"] == "home"]
    return max(homes, key=lambda b: b["dist_m"])["id"]


def test_lv_busbar_matches_hand_calculation(monkeypatch):
    build = network.build_network

    def without_pv(network_id):
        net = build(network_id)
        net.sgen.drop(net.sgen.index, inplace=True)
        return net
    monkeypatch.setattr(shortcircuit, "build_network", without_pv)
    trafo = build(VILLAGE).trafo.iloc[0]
    assert (trafo.sn_mva, trafo.vk_percent) == (0.4, 6.0)
    c, un = 1.1, 0.4                                   # pandapower c_max for LV with 10 % tolerance
    zq = c * un**2 / 250
    xq = zq / math.sqrt(1 + 0.1**2)
    z_q = complex(0.1 * xq, xq)
    zt, rt = trafo.vk_percent / 100 * un**2 / trafo.sn_mva, trafo.vkr_percent / 100 * un**2 / trafo.sn_mva
    xt = math.sqrt(zt**2 - rt**2)
    kt = 0.95 * c / (1 + 0.6 * xt * trafo.sn_mva / un**2)
    hand = c * un / (math.sqrt(3) * abs(z_q + kt * complex(rt, xt)))
    result = shortcircuit.check(VILLAGE, EV)
    assert result["station"]["bus"] == result["profile"][0]["bus"] == "station_lv"
    # 3 % is the acceptance bound; the source impedance is only ~3 % of the total, so a tighter bound pins it too.
    assert result["station"]["ik3_max_ka"] == pytest.approx(hand, rel=0.005)


def test_minimum_current_falls_along_the_feeder():
    home = far_home()
    profile = shortcircuit.check(VILLAGE, EV.model_copy(update={"bus_id": home}))["profile"]
    assert profile[0]["bus"] == "station_lv" and profile[-1]["bus"] == home and len(profile) > 3
    currents = [p["ik1_min_ka"] for p in profile]
    distances = [p["dist_m"] for p in profile]
    assert all(a > b for a, b in zip(currents, currents[1:]))
    assert all(a < b for a, b in zip(distances, distances[1:]))


HOME_24 = ConnectionRequest(kind="ev", bus_id="home_24", p_kw=22)


def checks(result):
    return {c["key"]: c for c in result["checks"]}


def test_feeder_fuse_is_sized_to_reach_the_weakest_bus_at_home_24():
    result = shortcircuit.check(VILLAGE, HOME_24)
    fuse = result["feeder_fuse"]
    assert fuse["assumed"] is True and fuse["by_cable_a"] == 250.0 and fuse["weakest_bus"] == "home_24"
    assert fuse["rating_a"] == fuse["by_reach_a"] < 250
    assert 5 * fuse["rating_a"] / 1000 <= fuse["weakest_ik1_min_ka"] == result["fault_currents"]["before"]["ik1_min_ka"]
    by_key = checks(result)
    assert list(by_key) == ["feeder_fuse_carries_load", "connection_fuse_trips", "feeder_reach", "switchgear_withstands"]
    reach = by_key["feeder_reach"]
    assert reach["holds"] and reach["counts"] is False and reach["caused_by_request"] is False
    assert "does not change it" in reach["detail"]
    assert by_key["connection_fuse_trips"]["holds"] and by_key["switchgear_withstands"]["holds"]
    assert result["connection_fuse"] == {"rating_a": 63.0, "assumed": True, "trip_current_ka": 0.315}
    assert result["holds"] == all(c["holds"] for c in result["checks"] if c["counts"])
    assert result["status"] == "check" and by_key["feeder_fuse_carries_load"]["assumed_limit"]
    entered = shortcircuit.check(result["network_id"], ConnectionRequest(kind="ev", bus_id=result["bus_id"], p_kw=22),
                                 settings={"feeder_fuse_a": 125})
    assert entered["status"] == "fails"
    assert [c["counts"] for c in result["checks"]] == [True, True, False, True]


def test_feeder_fuse_falls_when_trip_ratio_rises():
    ratings = [shortcircuit.check(VILLAGE, HOME_24, settings={"trip_ratio": r})["feeder_fuse"]["rating_a"] for r in (4, 5, 7)]
    assert ratings[0] >= ratings[1] > ratings[2]


def test_oversized_feeder_fuse_fails_reach_but_not_the_verdict():
    result = shortcircuit.check(VILLAGE, HOME_24, settings={"feeder_fuse_a": 400})
    by_key = checks(result)
    assert result["feeder_fuse"]["rating_a"] == 400 and result["feeder_fuse"]["assumed"] is False
    assert not by_key["feeder_reach"]["holds"] and by_key["feeder_reach"]["counts"] is False
    assert all(c["holds"] for c in result["checks"] if c["key"] != "feeder_reach")
    assert result["holds"]


def test_request_that_overloads_the_feeder_fuse_fails_and_the_network_without_it_passes():
    settings = {"feeder_fuse_a": 125}
    loaded = shortcircuit.check(VILLAGE, HOME_24, settings=settings)
    load = checks(loaded)["feeder_fuse_carries_load"]
    assert load["unit"] == "A" and load["limit"] == 125
    assert load["value_before"] <= 125 < load["value"]
    assert not load["holds"] and load["caused_by_request"] and not loaded["holds"]
    without = shortcircuit.check(VILLAGE, HOME_24.model_copy(update={"p_kw": 0}), settings=settings)
    assert checks(without)["feeder_fuse_carries_load"]["holds"] and without["holds"]
    assert checks(without)["feeder_fuse_carries_load"]["value"] == pytest.approx(load["value_before"])


def test_connection_fuse_follows_the_request_and_can_be_forced():
    assert shortcircuit.check(VILLAGE, EV.model_copy(update={"p_kw": 60}))["connection_fuse"]["rating_a"] == 125
    forced = shortcircuit.check(VILLAGE, HOME_24, settings={"connection_fuse_a": 200, "feeder_fuse_a": 400})
    trips = checks(forced)["connection_fuse_trips"]
    assert forced["connection_fuse"] == {"rating_a": 200, "assumed": False, "trip_current_ka": 1.0}
    assert not trips["holds"] and trips["counts"] and not forced["holds"]


def test_pv_raises_maximum_current_and_ev_does_not():
    home = far_home()
    pv = shortcircuit.check(VILLAGE, ConnectionRequest(kind="pv", bus_id=home, p_kw=30))["fault_currents"]
    ev = shortcircuit.check(VILLAGE, ConnectionRequest(kind="ev", bus_id=home, p_kw=22))["fault_currents"]
    assert pv["after"]["ik3_max_ka"] > pv["before"]["ik3_max_ka"] * 1.01
    assert ev["after"] == ev["before"]
    assert pv["after"]["ik1_min_ka"] == pv["before"]["ik1_min_ka"]


def test_parallel_cable_raises_minimum_current_at_far_home():
    request = ConnectionRequest(kind="ev", bus_id=far_home(), p_kw=22)
    plain = shortcircuit.check(VILLAGE, request)
    reinforced = shortcircuit.check(VILLAGE, request, measures=[Measure(kind="parallel_cable", to_bus=request.bus_id)])
    assert reinforced["fault_currents"]["after"]["ik1_min_ka"] > plain["fault_currents"]["after"]["ik1_min_ka"] * 1.2
    assert reinforced["feeder_fuse"]["by_reach_a"] >= plain["feeder_fuse"]["by_reach_a"]
    assert reinforced["feeder_fuse"]["rating_a"] >= plain["feeder_fuse"]["rating_a"]


def test_endpoint_is_repeatable_and_rejects_unusable_input(tmp_path):
    app = create_app(tmp_path / "studies.sqlite3")
    client = TestClient(app)
    body = {"network_id": VILLAGE, "request": {"kind": "ev", "bus_id": far_home(), "p_kw": 22},
            "settings": {"trip_ratio": 4}}
    first, second = client.post("/api/shortcircuit", json=body), client.post("/api/shortcircuit", json=body)
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    assert set(first.json()) == {"network_id", "bus_id", "kind", "holds", "status", "status_note", "fault_currents", "station", "feeder_fuse",
                                 "connection_fuse", "grid_strength", "profile", "checks", "settings", "assumptions"}
    assert first.json()["settings"]["trip_ratio"] == 4
    wrong_bus = client.post("/api/shortcircuit", json={**body, "request": {"kind": "ev", "bus_id": "home_999", "p_kw": 22}})
    assert wrong_bus.status_code == 422 and wrong_bus.json()["error"]["code"] == "unsupported_study"
    bad = client.post("/api/shortcircuit", json={**body, "settings": {"s_sc_min_mva": 500, "s_sc_max_mva": 250}})
    assert bad.status_code == 422
    app.state.calculation_wait_s = 0      # refuse at once instead of waiting for the turn
    with app.state.calculation_lock:
        assert client.post("/api/shortcircuit", json=body).status_code == 409


def test_cable_below_smallest_fuse_is_a_clear_error(monkeypatch):
    build = network.build_network

    def thin(network_id):
        net = build(network_id)
        net.line["max_i_ka"] = 0.02
        return net
    monkeypatch.setattr(shortcircuit, "build_network", thin)
    with pytest.raises(ValueError, match="feeder_fuse_a"):
        shortcircuit.check(VILLAGE, EV)
    assert shortcircuit.check(VILLAGE, EV, settings={"feeder_fuse_a": 16})["feeder_fuse"]["rating_a"] == 16


def test_switchgear_rating_counts_as_assumed_unless_entered():
    from gridform.models import ShortCircuitSettings
    low = ShortCircuitSettings.model_construct(_fields_set=set(), switchgear_ka=1.0)      # a default too low for the station
    assumed = shortcircuit.check(VILLAGE, HOME_24, settings=low)
    gear = checks(assumed)["switchgear_withstands"]
    assert not gear["holds"] and gear["assumed_limit"] and assumed["status"] == "check"
    entered = shortcircuit.check(VILLAGE, HOME_24, settings={"switchgear_ka": 1.0})
    assert not checks(entered)["switchgear_withstands"]["assumed_limit"] and entered["status"] == "fails"
    assert "entered" in entered["status_note"]
