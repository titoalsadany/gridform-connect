import json
import time

import pytest

from fastapi.testclient import TestClient
import pandapower as pp
from pandapower.networks import create_kerber_dorfnetz

from gridform.api import create_app
from gridform.planning_case import ChargingCase, compare, recommend


def test_import_preview_round_trip_and_workspace_boundary(tmp_path):
    path = tmp_path / "gridform.db"
    client = TestClient(create_app(path))
    other = TestClient(client.app)
    net = create_kerber_dorfnetz()
    net.ext_grid.loc[:, "vm_pu"] = 1.02
    net.line.loc[:, "df"] = 0.8
    net.load.at[net.load.index[0], "scaling"] = 0
    source = net.load.iloc[0]
    pp.create_sgen(net, source.bus, 0.1, scaling=0)
    res = client.post("/api/networks/import?preview=true&filename=site.json", content=pp.to_json(net))
    assert res.status_code == 200, res.text
    model = res.json()["id"]
    assert client.get(f"/api/networks/{model}").status_code == 404
    assert other.post(f"/api/networks/imported/{model}/accept").status_code == 404
    assert client.post(f"/api/networks/imported/{model}/accept").status_code == 200
    restarted = TestClient(create_app(path), cookies=client.cookies)
    exported = restarted.get(f"/api/networks/imported/{model}/exchange")
    assert exported.status_code == 200
    normalized = pp.from_json_string(exported.text)
    assert normalized.ext_grid.vm_pu.iloc[0] == 1.02
    assert (normalized.line.df == 0.8).all()
    assert normalized.load.p_mw.min() == 0
    assert normalized.sgen.p_mw.iloc[0] == 0
    assert other.get(f"/api/networks/{model}/topology").status_code == 404
    assert other.get(f"/api/networks/imported/{model}/exchange").status_code == 404
    receipt = restarted.get(f"/api/networks/imported/{model}/exchange?format=receipt").json()
    assert len(receipt["source_sha256"]) == 64
    assert receipt["conversion_comparison"]["vm_pu_buses"]["max_abs_delta"] < 1e-5


def test_charging_job_review_and_saved_evidence(tmp_path):
    path = tmp_path / "gridform.db"
    app = create_app(path)
    with TestClient(app) as client:
        res = client.post("/api/planning-cases", json={})
        assert res.status_code == 202, res.text
        url = f"/api/planning-cases/{res.json()['id']}"
        with TestClient(app) as other:
            assert other.get(url).status_code == 404
        for _ in range(200):
            job = client.get(url).json()
            if job["state"] not in {"queued", "running"}:
                break
            time.sleep(0.1)
        assert job["state"] == "completed", job
        today, future = job["result"]["stages"]
        managed, cable = today["options"][1:3]
        assert managed["delivered_kwh_per_car"] == 12 and managed["service_met"]
        assert managed["grid"]["status"] == "mixed_across_samples"
        assert cable["grid"]["status"] == "within_limits_all_samples"
        assert future["options"][1]["delivered_kwh_per_car"] == 8
        review = client.post(url + "/review", json={"decision": "needs_changes", "note": "Verify coincident demand."})
        assert review.status_code == 200
        assert review.json()["result"] == job["result"]
        assert review.json()["reviews"][0]["note"] == "Verify coincident demand."
        restarted = TestClient(create_app(path), cookies=client.cookies)
        assert restarted.get(url).json() == review.json()


def wait_for(client, job):
    for _ in range(300):
        record = client.get(f"/api/planning-cases/{job}").json()
        if record["state"] not in {"queued", "running"}:
            return record
        time.sleep(0.1)
    return record


@pytest.fixture(scope="module")
def studio(tmp_path_factory):
    """One completed two-window run shared by the Studio tests below."""
    app = create_app(tmp_path_factory.mktemp("studio") / "gridform.db")
    with TestClient(app) as client:
        res = client.post("/api/planning-cases", json={
            "label": "Two windows", "measured_fields": ["energy_kwh"],
            "windows": [{"arrive": 18, "depart": 2, "label": "Evening"}, {"arrive": 22, "depart": 6, "label": "Night"}]})
        assert res.status_code == 202, res.text
        record = wait_for(client, res.json()["id"])
        assert record["state"] == "completed", record
        yield app, client, record


def option(stage, name):
    return next(o for o in stage["options"] if o["option"] == name)


def test_combined_option_is_present_and_costed(studio):
    _, _, record = studio
    for stage in record["result"]["stages"]:
        assert [o["option"] for o in stage["options"]] == ["full_power", "managed", "cable", "cable_managed"]
        combined = option(stage, "cable_managed")
        assert combined["investment_eur"] == 12000
        assert combined["power_kw"] == min(6, stage["vehicles"] * 11)
        assert combined["grid"]["study_input"]["measures"][0]["kind"] == "parallel_cable"
    assert record["result"]["input_provenance"]["energy_kwh"] == "measured"
    assert record["result"]["input_provenance"]["charger_kw"] == "assumed"


def test_recommendation_needs_grid_and_energy_in_every_window():
    def row(name, status, met, cost, kw):
        return {"option": name, "grid": {"status": status}, "service_met": met, "investment_eur": cost,
                "power_kw": kw, "requested_kwh_per_car": 12,
                "windows": [{"label": "Evening", "service_met": met, "delivered_kwh_per_car": 12 if met else 8}]}
    rows = [row("full_power", "within_limits_all_samples", False, None, 44),
            row("managed", "mixed_across_samples", True, None, 4),
            row("cable", "within_limits_all_samples", True, 12000, 22),
            row("cable_managed", "within_limits_all_samples", True, 12000, 6)]
    # Cheapest passing option wins; equal cost goes to less curtailment.
    assert recommend(rows)["option"] == "cable"
    rows[2]["grid"]["status"] = "violation_all_samples"
    assert recommend(rows)["option"] == "cable_managed"
    rows[3]["windows"][0].update(service_met=False, delivered_kwh_per_car=9)
    rows[3]["service_met"] = False
    none = recommend(rows)
    assert none["option"] is None
    assert "9 of 12 kWh" in none["reason"] and "every sampled case" in none["reason"]


def test_run_recommendation_passes_both_checks(studio):
    _, _, record = studio
    for stage in record["result"]["stages"]:
        chosen = stage["recommendation"]["option"]
        if chosen is not None:
            picked = option(stage, chosen)
            assert picked["grid"]["status"] == "within_limits_all_samples"
            assert all(w["service_met"] for w in picked["windows"])
    future = record["result"]["stages"][1]
    assert future["recommendation"]["option"] == "cable_managed"
    assert not option(future, "managed")["service_met"]


def test_binding_margin_sign(studio):
    _, _, record = studio
    future = record["result"]["stages"][1]
    overloaded, fine = option(future, "full_power"), option(future, "cable_managed")
    assert overloaded["grid"]["status"] == "violation_all_samples" and overloaded["binding"]["margin"] < 0
    assert fine["grid"]["status"] == "within_limits_all_samples" and fine["binding"]["margin"] >= 0
    low = overloaded["binding"]
    assert low["kind"] == "voltage_low" and low["unit"] == "pu"
    assert low["margin"] == pytest.approx(low["value"] - low["limit"])
    assert future["binding"]["margin"] == overloaded["binding"]["margin"]
    assert record["result"]["baseline"]["binding"]["margin"] >= 0


def test_windows_matrix_shape(studio):
    _, _, record = studio
    for stage in record["result"]["stages"]:
        matrix = stage["scenario_grid"]
        assert matrix["demand"] == [0.8, 1.0, 1.2] and matrix["windows"] == ["Evening", "Night"]
        assert set(matrix["options"]) == {"full_power", "managed", "cable", "cable_managed"}
        for rows in matrix["options"].values():
            assert len(rows) == 3 and all(len(cells) == 2 and set(cells[0]) == {"grid_ok", "energy_met"} for cells in rows)
    assert ChargingCase(hours=10).windows[0].depart == 4 and ChargingCase().windows[0].hours == 8


def test_decisions_append_with_history(studio):
    _, client, record = studio
    url = f"/api/planning-cases/{record['id']}/decision"
    assert client.post(url, json={"stage": "today", "option": "managed"}).status_code == 200
    saved = client.post(url, json={"stage": "today", "option": "cable_managed", "note": "Phase it in."}).json()
    decisions = saved["decisions"]
    assert [d["option"] for d in decisions["history"]] == ["managed", "cable_managed"]
    assert decisions["latest"]["today"]["note"] == "Phase it in." and decisions["latest"]["future"] is None
    assert client.post(url, json={"stage": "today", "option": "battery"}).status_code == 422
    assert client.post(url, json={"stage": "later", "option": "cable"}).status_code == 422
    assert client.post("/api/planning-cases/nope/decision", json={"stage": "today", "option": "cable"}).status_code == 404
    runs = client.get("/api/planning-cases").json()
    assert runs[0]["label"] == "Two windows" and runs[0]["decision"]["today"]["option"] == "cable_managed"
    assert client.post("/api/planning-cases", json={"measured_fields": ["colour"]}).status_code == 422
    assert client.post("/api/planning-cases", json={"label": "x" * 61}).status_code == 422


def test_compare_and_legacy_results(studio):
    app, client, record = studio
    legacy_result = {"input": {"network_id": "five_house_v1", "bus_id": "house_5", "hours": 8},
                     "baseline": {"status": "within_limits_all_samples", "cases": []},
                     "stages": [{"stage": "today", "vehicles": 2, "options": [
                         {"option": "managed", "grid": {"status": "mixed_across_samples", "cases": []}, "power_kw": 4,
                          "requested_kwh_per_car": 12, "delivered_kwh_per_car": 12, "service_met": True,
                          "investment_eur": None}]}]}
    with app.state.store._connect() as db:
        owner = db.execute("SELECT owner FROM case_jobs WHERE id=?", (record["id"],)).fetchone()[0]
        db.execute("INSERT INTO case_jobs VALUES ('legacy', ?, 'completed', '2026-01-01T00:00:00+00:00', ?, ?, NULL)",
                   (owner, json.dumps(legacy_result["input"]), json.dumps(legacy_result)))
    legacy = client.get("/api/planning-cases/legacy")
    assert legacy.status_code == 200 and legacy.json()["decisions"]["history"] == []
    assert client.post("/api/planning-cases/legacy/decision", json={"stage": "today", "option": "cable_managed"}).status_code == 422
    assert client.post("/api/planning-cases/legacy/decision", json={"stage": "today", "option": "managed"}).status_code == 200
    res = client.get(f"/api/planning-cases/compare?ids={record['id']},legacy")
    assert res.status_code == 200, res.text
    new, old = res.json()["cases"]
    assert new["label"] == "Two windows" and len(new["stages"][0]["options"]) == 4
    assert new["stages"][1]["recommendation"]["option"] == "cable_managed"
    assert new["stages"][0]["options"][0]["binding"]["margin"] < 0
    assert old["label"] is None and old["stages"][0]["recommendation"] is None
    assert old["stages"][0]["options"][0]["binding"] is None and old["decision"]["today"]["option"] == "managed"
    assert client.get(f"/api/planning-cases/compare?ids={record['id']}").status_code == 422
    with TestClient(app) as other:
        assert other.get(f"/api/planning-cases/compare?ids={record['id']},legacy").status_code == 404


def test_legacy_hours_near_midnight_make_a_valid_window_that_reruns(studio):
    _, client, _ = studio
    case = ChargingCase(hours=5.9)                                  # 18:00 + 5.9 h = 23:54
    assert case.windows[0].depart == pytest.approx(23.9) and case.windows[0].hours == pytest.approx(5.9)
    assert ChargingCase(hours=6).windows[0].depart == 0
    saved = case.model_dump(mode="json")                            # what is stored, then posted again to rerun
    assert ChargingCase.model_validate(saved).windows == case.windows
    res = client.post("/api/planning-cases", json=saved)
    assert res.status_code == 202, res.text
    assert wait_for(client, res.json()["id"])["state"] == "completed"
    assert client.post("/api/planning-cases", json={"windows": [{"arrive": 24, "depart": 2, "label": "x"}]}).status_code == 422


def test_compare_handles_windows_across_midnight_and_equal_times():
    spec = ChargingCase(windows=[{"arrive": 22, "depart": 6, "label": "Night"}, {"arrive": 9, "depart": 9, "label": "Round the clock"}],
                        energy_kwh=100, charger_kw=11)
    result = compare(spec, lambda: False)
    night, full_day = result["stages"][0]["options"][0]["windows"]
    assert night["hours"] == 8 and full_day["hours"] == 24
    # 2 cars x 11 kW share 22 kW: 8 h deliver 88 kWh per car (target 100 missed); 24 h reach the target
    assert night["delivered_kwh_per_car"] == pytest.approx(88) and not night["service_met"]
    assert full_day["delivered_kwh_per_car"] == 100 and full_day["service_met"]
    assert result["stages"][0]["options"][0]["service_met"] is False


def test_decision_and_compare_are_scoped_to_the_owner(studio):
    app, client, record = studio
    with app.state.store._connect() as db:
        owner, state, created, spec, result = db.execute(
            "SELECT owner, state, started, input, result FROM case_jobs WHERE id=?", (record["id"],)).fetchone()[:5]
        db.execute("INSERT INTO case_jobs VALUES ('twin', ?, ?, ?, ?, ?, NULL)", (owner, state, created, spec, result))
    ids = f"{record['id']},twin"
    assert client.get(f"/api/planning-cases/compare?ids={ids}").status_code == 200       # the owner can compare them
    with TestClient(app) as other:
        assert other.post(f"/api/planning-cases/{record['id']}/decision", json={"stage": "today", "option": "cable"}).status_code == 404
        assert other.get(f"/api/planning-cases/compare?ids={ids}").status_code == 404
