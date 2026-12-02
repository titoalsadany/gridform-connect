"""Year simulation: the screen against pandapower and the day simulation, control, monotony, speed and the endpoint."""
import json
import time
from datetime import datetime

import numpy as np
import pytest
from fastapi.testclient import TestClient

from gridform import timeseries, year
from gridform.api import create_app
from gridform.models import ConnectionRequest, StudyLimits
from gridform.network import day_profiles, study_profile, year_profiles

VILLAGE, FAR = "simbench_rural3_v1", "home_24"
CHARGER = ConnectionRequest(kind="ev", bus_id=FAR, p_kw=22)
_RUNS = {}


def _run(scale):
    if scale not in _RUNS:
        began = time.perf_counter()
        _RUNS[scale] = year.simulate_year(VILLAGE, CHARGER, demand_scale=scale), time.perf_counter() - began
    return _RUNS[scale]


def _study(start=72):
    return year.YearStudy(VILLAGE, FAR, StudyLimits(**study_profile(VILLAGE)["limits"]), start=start)


def _by_key(result):
    return {s["key"]: s["summary"] for s in result["scenarios"]}


def test_year_profiles_cover_every_profile_of_the_network():
    profiles = year_profiles(VILLAGE)
    assert profiles["steps"] == 35136 and profiles["start"] == "2016-01-01T00:00"
    assert profiles["sgen_profile"] == day_profiles(VILLAGE)["sgen_profile"]
    assert year_profiles("five_house_v1") is None


def test_screen_matches_pandapower_on_random_quarter_hours():
    study = _study()
    steps = np.sort(np.random.default_rng(25).choice(study.steps, size=25, replace=False))
    today = np.zeros(study.steps)
    voltages, _, settled = study.sweep(today, steps)
    assert settled.all()
    exact = study.solve(today, steps)
    assert np.abs(np.abs(voltages) - exact["vm"].T).max() < 2e-3
    assert np.abs(study.screen(today, steps)["v_min"] - exact["v_min"]).max() < 2e-3


def test_year_and_day_agree_on_the_stored_winter_day():
    day = timeseries.simulate(VILLAGE, CHARGER, control=False)
    stored = datetime.strptime(day_profiles(VILLAGE)["days"]["winter"]["date"], "%d.%m.%Y")
    index = (stored - datetime(2016, 1, 1)).days
    start = timeseries.peak_start(VILLAGE, "winter", 22, 30)
    study = _study(start)
    device = year.ev_year(22, 30, start, study.days)[0]
    steps = np.arange(index * 96, index * 96 + 96)
    assert np.array_equal(device[steps], day["scenarios"][1]["series"]["device_kw"])
    assert np.array_equal(study.source_vm[steps], day["day"]["source_vm_by_quarter_hour"])
    screened = study.screen(device, steps)
    for key in ("v_min", "v_max"):
        assert np.abs(screened[key] - np.array(day["scenarios"][1]["series"][key])).max() < 2e-3
    assert _run(1.0)[0]["ev"]["start"] == day["ev"]["start"]


def test_year_and_day_agree_on_the_stored_summer_day_with_solar():
    solar = ConnectionRequest(kind="pv", bus_id=FAR, p_kw=30)
    day = timeseries.simulate(VILLAGE, solar, control=False)
    assert day["day"]["key"] == "summer"
    stored = datetime.strptime(day_profiles(VILLAGE)["days"]["summer"]["date"], "%d.%m.%Y")
    index = (stored - datetime(2016, 1, 1)).days
    study = _study()
    steps = np.arange(index * 96, index * 96 + 96)
    # one rule for the 20 kV source: the day and the year set the same value in every quarter-hour
    assert np.array_equal(study.source_vm[steps], day["day"]["source_vm_by_quarter_hour"])
    assert 0 < day["day"]["quarter_hours_importing"] < 96
    device = -30 * study.pv_shape
    screened = study.screen(device, steps)
    for key in ("v_min", "v_max"):
        assert np.abs(screened[key] - np.array(day["scenarios"][1]["series"][key])).max() < 2e-3


def test_dimming_removes_what_the_charger_causes_and_reports_the_rest():
    result = _run(2.0)[0]
    by = _by_key(result)
    request, controlled = by["request"], by["controlled"]
    assert request["quarter_hours_outside"] > 0 and controlled["quarter_hours_outside"] < request["quarter_hours_outside"]
    assert controlled["quarter_hours_reduced"] > 0
    reasons = controlled["still_outside_because"]
    assert sum(r["quarter_hours"] for r in reasons) == controlled["quarter_hours_outside"]
    assert {r["reason"] for r in reasons} <= {"outside_without_request", "outside_at_minimum"}
    assert controlled["energy_kwh"] > 0
    assert controlled["energy_kwh"] + controlled["energy_missing_kwh"] == pytest.approx(controlled["energy_wanted_kwh"], abs=0.2)
    assert 0 <= controlled["energy_missing_percent"] <= 100


def test_more_demand_never_gives_fewer_quarter_hours_outside():
    counts = [_by_key(_run(scale)[0]) for scale in (1.0, 1.5, 2.0)]
    for key in ("today", "request"):
        values = [c[key]["quarter_hours_outside"] for c in counts]
        assert values == sorted(values)
    assert counts[-1]["request"]["quarter_hours_outside"] > 0


def test_village_year_is_fast_and_compact():
    result, seconds = _run(2.0)
    assert seconds < 15
    assert result["year"]["quarter_hours"] == 35136 and result["confirmed"]["power_flows"] <= year.CONFIRM_MAX + year.SAMPLE
    assert result["confirmed"]["largest_voltage_difference_pu"] < 2e-3
    for scenario in result["scenarios"]:
        assert len(scenario["duration"]["v_min"]) == year.POINTS and len(scenario["daily"]["v_min"]) == result["year"]["days"]
        assert len(scenario["summary"]["monthly_quarter_hours"]) == 12
        assert sum(scenario["summary"]["monthly_quarter_hours"]) == scenario["summary"]["quarter_hours_outside"]


def test_year_endpoint(tmp_path):
    client = TestClient(create_app(tmp_path / "s.sqlite3"))
    body = {"network_id": VILLAGE, "request": {"kind": "ev", "bus_id": FAR, "p_kw": 22}}
    first, second = client.post("/api/year", json=body), client.post("/api/year", json=body)
    assert first.status_code == 200 and first.json() == second.json()
    assert [s["key"] for s in first.json()["scenarios"]] == ["today", "request", "controlled"]
    no_year = client.post("/api/year", json={"network_id": "five_house_v1", "request": {"kind": "ev", "bus_id": "house_5", "p_kw": 11}})
    assert no_year.status_code == 422 and "no year profiles" in no_year.json()["error"]["message"]
    assert client.post("/api/year", json={**body, "demand_scale": 9}).status_code == 422


def test_a_charger_at_or_below_the_dimming_floor_reports_no_reduced_quarter_hours():
    small = ConnectionRequest(kind="ev", bus_id=FAR, p_kw=3.7)
    controlled = _by_key(year.simulate_year(VILLAGE, small, demand_scale=2.0))["controlled"]
    assert controlled["quarter_hours_reduced"] == 0
    assert "cannot reduce" in controlled["reduction"]
    assert {r["reason"] for r in controlled["still_outside_because"]} <= {"outside_without_request", "outside_at_minimum"}


def test_quarter_hours_the_screen_cannot_settle_are_re_solved_or_flagged(monkeypatch):
    monkeypatch.setattr(year, "MAX_SWEEPS", 1)
    result = year.simulate_year(VILLAGE, CHARGER, control=False)
    confirmed = result["confirmed"]
    assert confirmed["screen_not_converged"] > year.CONFIRM_MAX
    assert confirmed["not_converged"] == confirmed["screen_not_converged"] - year.CONFIRM_MAX - confirmed["sample"]
    assert "did not settle" in confirmed["not_converged_text"]
    json.dumps(result, allow_nan=False)
    for scenario in result["scenarios"]:
        summary = scenario["summary"]
        assert summary["quarter_hours_not_converged"] > 0 and not summary["fits"]
        assert all(kind["confirmed"] for kind in summary["by_kind"].values())
    # with the sweep settling, every value is used and nothing is flagged
    normal = _run(1.0)[0]
    assert normal["confirmed"]["not_converged"] == normal["confirmed"]["screen_not_converged"] == 0
    assert all(s["summary"]["quarter_hours_not_converged"] == 0 for s in normal["scenarios"])


def test_every_worst_value_is_a_pandapower_result():
    for scenario in _run(2.0)[0]["scenarios"]:
        assert all(kind["confirmed"] for kind in scenario["summary"]["by_kind"].values())
