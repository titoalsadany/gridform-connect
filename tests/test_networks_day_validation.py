"""Second network, auto-resolve, day simulation and the validation table."""
import numpy as np
import pytest
from fastapi.testclient import TestClient

from gridform import batch, timeseries, validation
from gridform.api import create_app
from gridform.models import ConnectionRequest
from gridform.network import build_network, day_profiles, topology

VILLAGE, URBAN = "simbench_rural3_v1", "simbench_urban6_v1"


def _rows(text, network):
    return batch.parse_requests(text.encode(), "r.csv", network)


def test_urban_network_is_packaged_and_differs_from_the_village():
    topo = topology(URBAN)
    assert topo["totals"]["homes"] == 53 and topo["totals"]["customers"] == 111 and topo["station"]["sn_kva"] == 630
    assert len(topo["feeders"]) == 7 and topo["has_day_profiles"]
    assert topology(VILLAGE)["model_hash"] != topo["model_hash"]


def test_urban_queue_is_limited_by_cable_loading_not_voltage():
    rows, errors = _rows("id,kind,bus,p_kw\n" + "".join(f"U{i},ev,{b},22\n" for i, b in enumerate((34, 33, 32, 31, 30, 29))), URBAN)
    out = batch.run_batch(rows, errors, network_id=URBAN, mode="queue")
    last = out["variants"]["U5"]
    assert out["variants"]["U0"]["approved"] and not last["approved"]
    worst = max(last["cases"].values(), key=lambda c: max(c["L"]))
    assert max(worst["L"]) > 100 and min(worst["V"]) > 0.90


def test_auto_mode_takes_a_tap_step_and_keeps_it_for_later_requests():
    rows, errors = _rows("id,kind,bus,p_kw\nA,ev,24,22\nB,ev,12,11\n", VILLAGE)
    assert batch.run_batch(rows, errors, network_id=VILLAGE, mode="queue")["variants"]["A"]["approved"] is False
    out = batch.run_batch(rows, errors, network_id=VILLAGE, mode="auto")
    a, b = out["variants"]["A"], out["variants"]["B"]
    assert a["resolution"]["method"] == "tap_step" and a["resolution"]["approved_kw"] == 22 and a["approved"]
    assert all(case["ok"] and min(case["V"]) >= 0.90 and max(case["V"]) <= 1.10 for case in a["cases"].values())
    assert out["adopted_measures"] == [{"kind": "tap_step", "steps": -1, "to_bus": None}]
    # the later request is checked on the grid with the tap moved and with A in it
    assert b["measures"] == out["adopted_measures"] and b["existing"][0]["p_kw"] == 22
    untouched = batch.run_batch(rows[1:], network_id=VILLAGE, mode="queue")["variants"]["B"]
    assert min(b["base"]["last_0.9"]["V"]) != min(untouched["base"]["last_0.9"]["V"])


def test_auto_mode_limits_power_with_a_reserve_and_reports_what_blocks_the_rest():
    data = open("src/gridform/web/sample_requests_urban.csv", "rb").read()
    rows, errors = batch.parse_requests(data, "u.csv", URBAN)
    out = batch.run_batch(rows, errors, network_id=URBAN, mode="auto")
    limited = out["variants"]["NA-3106"]
    assert limited["resolution"]["method"] == "limit_power" and 4.2 <= limited["p"] < 22 and limited["approved"]
    busiest = max(max(case["L"]) for case in limited["cases"].values())
    assert 94 < busiest <= 95                                   # the largest power that keeps the 5 % reserve
    blocked = out["variants"]["NA-3107"]
    assert not blocked["approved"] and blocked["resolution"]["blocked_by"]["kind"] == "line_loading"
    assert blocked["resolution"]["second_cable_fits"] is True and out["adopted_measures"] == []
    assert out["summary"]["resolved"] == 1


def test_day_profiles_are_two_full_days_for_every_profile_in_the_network():
    for network in (VILLAGE, URBAN):
        profiles, net = day_profiles(network), build_network(network)
        for day in profiles["days"].values():
            assert set(net.load.profile) <= set(day["load"]) and all(len(v["p"]) == 96 for v in day["load"].values())
        assert set(profiles["sgen_profile"]) == set(net.sgen.name)
    assert day_profiles("five_house_v1") is None


def test_day_simulation_adds_the_request_and_delivers_the_energy():
    result = timeseries.simulate(VILLAGE, ConnectionRequest(kind="ev", bus_id="home_24", p_kw=22), control=False)
    today, asked = (s for s in result["scenarios"])
    assert result["day"]["key"] == "winter" and len(asked["series"]["v_bus"]) == 96
    assert asked["summary"]["energy_kwh"] == pytest.approx(30) and today["summary"]["energy_kwh"] == 0
    charging = np.array(asked["series"]["device_kw"]) > 0
    assert (np.array(asked["series"]["v_bus"])[charging] < np.array(today["series"]["v_bus"])[charging]).all()
    assert (np.array(asked["series"]["v_bus"])[~charging] == np.array(today["series"]["v_bus"])[~charging]).all()
    # the measured-style peak is well below the sum of rated demand that the static check scales
    assert result["day"]["coincidence"] < 0.6


def test_control_loop_dims_only_where_needed_and_keeps_the_energy():
    result = timeseries.simulate(VILLAGE, ConnectionRequest(kind="ev", bus_id="home_24", p_kw=22), demand_scale=2.0)
    by = {s["key"]: s for s in result["scenarios"]}
    assert by["today"]["summary"]["fits"] and not by["request"]["summary"]["fits"]
    controlled = by["controlled"]
    assert controlled["summary"]["fits"] and controlled["summary"]["energy_kwh"] == pytest.approx(30)
    assert [p["quarter_hours_outside"] for p in controlled["passes"]] == [by["request"]["summary"]["quarter_hours_outside"], 0]
    power = np.array(controlled["series"]["device_kw"])
    was_bad = ~np.array(by["request"]["series"]["ok"])
    assert (power[was_bad] == pytest.approx(timeseries.DIM_KW)) and power.max() == 22


def test_battery_takes_load_off_the_grid_while_the_charger_runs():
    result = timeseries.simulate(VILLAGE, ConnectionRequest(kind="ev", bus_id="home_24", p_kw=22), control=False,
                                 battery_kwh=15, battery_kw=11, demand_scale=2.0)
    by = {s["key"]: s for s in result["scenarios"]}
    battery = by["battery"]
    assert battery["summary"]["lowest_v"] > by["request"]["summary"]["lowest_v"]
    assert max(battery["series"]["soc_kwh"]) == pytest.approx(15, abs=0.01) and min(battery["series"]["soc_kwh"]) >= 0
    assert min(battery["series"]["battery_kw"]) == -11


def test_day_simulation_rejects_networks_without_profiles_and_bad_input():
    with pytest.raises(ValueError, match="no time profiles"):
        timeseries.simulate("five_house_v1", ConnectionRequest(kind="ev", bus_id="house_5", p_kw=11))
    with pytest.raises(ValueError, match="demand factor"):
        timeseries.simulate(VILLAGE, ConnectionRequest(kind="ev", bus_id="home_24", p_kw=11), demand_scale=9)


def test_independent_sweep_matches_the_engine_and_notices_a_changed_cable():
    net = build_network(VILLAGE)
    net.ext_grid["vm_pu"] = 0.965
    import pandapower as pp
    from gridform.engine import solver_settings
    pp.runpp(net, **solver_settings(net))
    own = validation.independent_sweep(net)
    assert max(abs(own[i] - net.res_bus.vm_pu.at[i]) for i in own) < 1e-4
    net.line.loc[net.line.index[:20], "r_ohm_per_km"] *= 3          # a different network must give a different answer
    changed = validation.independent_sweep(net)
    assert max(abs(changed[i] - net.res_bus.vm_pu.at[i]) for i in changed) > 1e-3


def test_shipped_validation_file_matches_a_fresh_calculation():
    shipped = validation.validation()
    assert shipped["calculated"] in ("shipped with this version", "just now")
    assert shipped["context"] == validation._context() and len(shipped["networks"]) == 3
    assert all(n["passed"] == n["total"] == 6 for n in shipped["networks"])
    fresh = validation.validate("five_house_v1")
    assert fresh == next(n for n in shipped["networks"] if n["network"] == "five_house_v1")


def test_api_day_and_validation(tmp_path):
    client = TestClient(create_app(tmp_path / "s.sqlite3"))
    body = {"network_id": URBAN, "request": {"kind": "pv", "bus_id": "home_34", "p_kw": 30}, "battery_kwh": 10, "battery_kw": 5}
    day = client.post("/api/timeseries", json=body).json()
    assert day["day"]["key"] == "summer" and [s["key"] for s in day["scenarios"]] == ["today", "request", "controlled", "battery"]
    assert client.post("/api/timeseries", json={**body, "network_id": "five_house_v1", "request": {"kind": "ev", "bus_id": "house_5", "p_kw": 11}}).status_code == 422
    assert client.post("/api/timeseries", json={**body, "battery_kwh": 500}).status_code == 422
    assert client.get("/api/validation").json()["networks"][1]["network"] == URBAN
    urban = client.get("/sample_requests_urban.csv").content
    sample = client.post(f"/api/batch?filename=sample_requests_urban.csv&network={URBAN}&mode=queue", content=urban).json()
    assert sample["summary"]["total"] == 12 and sample["summary"]["approved"] < 12
