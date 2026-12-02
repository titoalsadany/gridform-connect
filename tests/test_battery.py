"""The optimised battery is checked with independent power flows and against the fixed battery rule."""
import numpy as np
import pytest
from fastapi.testclient import TestClient

from gridform import battery, timeseries
from gridform.api import create_app
from gridform.models import ConnectionRequest, StudyLimits
from gridform.network import VILLAGE_ID, study_profile

CHARGER = ConnectionRequest(kind="ev", bus_id="home_24", p_kw=22)
SOLAR = ConnectionRequest(kind="pv", bus_id="home_24", p_kw=120)     # smallest round size that breaks 1.1 p.u. on the summer day
ETA, H = timeseries.ONE_WAY_EFFICIENCY, timeseries.HOURS


@pytest.fixture(scope="module")
def village():
    return battery.optimise(VILLAGE_ID, CHARGER, demand_scale=2.0)


@pytest.fixture(scope="module")
def solar():
    return battery.optimise(VILLAGE_ID, SOLAR)


def independent(day, request, grid_kw, demand_scale=1.0, start=72):
    limits = StudyLimits(**study_profile(VILLAGE_ID)["limits"])
    study = timeseries.DayStudy(VILLAGE_ID, day, request.bus_id, limits, demand_scale, (), 30.0, start)
    return int((~study.run(np.array(grid_kw))["ok"]).sum())


def check_schedule(out, sign):
    s, kwh = out["schedule"], out["battery"]["kwh"]
    device, charge, discharge, soc, grid = (np.array(s[k]) for k in ("device_kw", "charge_kw", "discharge_kw", "soc_kwh", "grid_kw"))
    assert out["energy"]["delivered_kwh"] == pytest.approx(out["energy"]["wanted_kwh"], abs=0.05)
    assert device.sum() * H == pytest.approx(out["energy"]["wanted_kwh"], abs=0.05)
    assert np.allclose(grid, device + sign * (charge - discharge), atol=2e-3)
    assert (grid >= -1e-6).all() and (grid <= np.array(s["cap_kw"]) + 2e-3).all()
    assert (soc >= -1e-6).all() and (soc <= kwh + 1e-3).all()
    # cyclic: the step before the first is the last one
    assert np.allclose(soc, np.roll(soc, 1) + ETA * charge * H - discharge * H / ETA, atol=3e-3)
    assert not ((charge > 1e-6) & (discharge > 1e-6)).any()
    assert out["energy"]["losses_kwh"] > 0


def test_charger_at_double_demand_is_fixed_and_survives_an_independent_power_flow(village):
    assert village["request_alone"]["quarter_hours_outside"] > 0
    assert village["feasible"] and village["needed"] and village["verified"]["quarter_hours_outside"] == 0
    start = timeseries.peak_start(VILLAGE_ID, "winter", 22, 30.0)
    assert independent("winter", CHARGER, village["schedule"]["grid_kw"], 2.0, start) == 0
    assert 0 < village["battery"]["kwh"] <= 40 and 0 < village["battery"]["kw"] <= 22


def test_charger_schedule_keeps_energy_and_state_of_charge(village):
    check_schedule(village, 1)
    wanted, _ = timeseries.ev_curve(22, 30.0, timeseries.peak_start(VILLAGE_ID, "winter", 22, 30.0))
    assert village["schedule"]["device_kw"] == [round(float(x), 3) for x in wanted]


def test_optimised_battery_is_no_larger_than_the_smallest_working_fixed_rule(village):
    fixed = village["fixed_rule"]
    assert fixed["same_size"]["kwh"] >= village["battery"]["kwh"]
    if fixed["smallest_working_kwh"] != "none":
        assert village["battery"]["kwh"] <= fixed["smallest_working_kwh"]


def test_no_battery_needed_when_the_request_fits():
    out = battery.optimise(VILLAGE_ID, CHARGER)
    assert out["needed"] is False and out["battery"] == {"kwh": 0.0, "kw": 0.0}
    assert out["request_alone"]["quarter_hours_outside"] == 0 and "schedule" not in out


def test_too_small_a_limit_is_refused_with_a_reason(village):
    out = battery.optimise(VILLAGE_ID, CHARGER, demand_scale=2.0, max_kwh=village["battery"]["kwh"] / 2)
    assert out["feasible"] is False and out["battery"] is None
    assert "No battery of up to" in out["reason"] and out["cannot_cover"]


def test_large_solar_on_the_summer_day_is_never_curtailed(solar):
    assert solar["day"]["key"] == "summer" and solar["request_alone"]["quarter_hours_outside"] > 0
    assert solar["feasible"] and solar["verified"]["quarter_hours_outside"] == 0
    assert independent("summer", SOLAR, -np.array(solar["schedule"]["grid_kw"])) == 0
    check_schedule(solar, -1)


def test_endpoint_returns_the_same_plan_twice(tmp_path):
    client = TestClient(create_app(tmp_path / "studies.sqlite3"))
    body = {"request": {"kind": "ev", "bus_id": "home_24", "p_kw": 22}, "demand_scale": 2.0, "max_kwh": 30}
    first, second = client.post("/api/battery/optimise", json=body), client.post("/api/battery/optimise", json=body)
    assert first.status_code == 200 and second.status_code == 200
    assert first.json() == second.json() and first.json()["feasible"]
    assert client.post("/api/battery/optimise", json={**body, "max_kw": 80}).status_code == 422
