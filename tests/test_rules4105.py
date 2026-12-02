"""VDE-AR-N 4105 voltage change rule and the single-phase check with unbalanced power flow."""
from copy import deepcopy

import numpy as np
import pytest
from fastapi.testclient import TestClient
from pandapower.pf.runpp_3ph import runpp_3ph

from gridform import engine, rules4105, sequence, validation
from gridform.api import create_app
from gridform.models import ConnectionRequest, StudyInput, StudyLimits, UncertaintySweep
from gridform.network import VILLAGE_ID, study_profile

FAR = validation._far_home(VILLAGE_ID)[0]["id"]


def pv(kw, bus=FAR):
    return ConnectionRequest(kind="pv", bus_id=bus, p_kw=kw)


def test_three_phase_unbalanced_flow_matches_balanced_engine():
    request = ConnectionRequest(kind="ev", bus_id=FAR, p_kw=11)
    profile = study_profile(VILLAGE_ID)
    balanced = engine.assess(StudyInput(network_id=VILLAGE_ID, request=request, limits=StudyLimits(**profile["limits"]),
                                        uncertainty=UncertaintySweep(**profile["sweep"])))["cases"]
    cases = list(rules4105._cases(VILLAGE_ID, ()))
    assert len(cases) == len(balanced) == 18        # six SimBench study cases x three load samples
    for (scenario, multiplier, net), reference in zip(cases, balanced):
        assert (scenario["id"], multiplier) == (reference["scenario"], reference["load_multiplier"])
        engine._add_device(net, request, scenario, "connection_request")
        runpp_3ph(sequence.add_sequence_data(net), numba=False)
        expected = np.array([b["vm_pu"] for b in reference["proposed"]["buses"]])
        phases = net.res_bus_3ph[["vm_a_pu", "vm_b_pu", "vm_c_pu"]].to_numpy()
        assert np.abs(phases - expected[:, None]).max() < 1e-3


def test_single_phase_charger_lowers_phase_a_and_unbalances():
    result = rules4105.phase_check(VILLAGE_ID, ConnectionRequest(kind="ev", bus_id=FAR, p_kw=4.6))
    single, three = result["summary"]["single_phase"], result["summary"]["three_phase"]
    assert single["lowest"]["phase"] == "A"
    assert single["lowest"]["vm_pu"] < three["lowest"]["vm_pu"] - 1e-3
    assert single["max_unbalance_percent"] > 0.1 and three["max_unbalance_percent"] < 1e-6
    assert len(result["cases"]) == 18 and all({"single_phase", "three_phase"} <= set(c) for c in result["cases"])
    assert any(text == sequence.ASSUMPTIONS["transformer"] for text in result["assumptions"])


def test_three_phase_only_runs_one_variant():
    result = rules4105.phase_check(VILLAGE_ID, ConnectionRequest(kind="ev", bus_id=FAR, p_kw=11), phases=3)
    assert result["summary"]["single_phase"] is None and result["rule"]["holds"]
    assert all("single_phase" not in c for c in result["cases"])


@pytest.mark.parametrize("kw, holds", [(4.6, True), (5, False)])
def test_single_phase_limit(kw, holds):
    rule = rules4105.phase_check(VILLAGE_ID, ConnectionRequest(kind="ev", bus_id=FAR, p_kw=kw))["rule"]
    assert rule["limit_kva"] == 4.6 and rule["holds"] is holds


def test_voltage_rise_grows_and_flips_at_largest_size():
    rises = [rules4105.voltage_change(VILLAGE_ID, pv(kw)) for kw in (2, 5, 10)]
    assert all(a["after"]["max_rise_percent"] < b["after"]["max_rise_percent"] for a, b in zip(rises, rises[1:]))
    assert all(r["before"] == rises[0]["before"] and r["added_by_request_pp"] > 0 for r in rises)
    largest = rises[0]["largest_pv_kw"]
    assert 0 < largest < 60 and not rises[0]["largest_pv_capped"]
    assert rules4105.voltage_change(VILLAGE_ID, pv(largest))["holds"]
    assert not rules4105.voltage_change(VILLAGE_ID, pv(largest + 0.5))["holds"]
    assert rises[0]["limit_percent"] == 3.0 and rises[0]["assumptions"]


def test_voltage_change_does_not_apply_to_chargers():
    result = rules4105.voltage_change(VILLAGE_ID, ConnectionRequest(kind="ev", bus_id=FAR, p_kw=11))
    assert result["applies"] is False and result["reason"]


def test_non_convergence_is_a_clear_value_error():
    with pytest.raises(ValueError, match="did not converge in the high-demand single-phase case"):
        rules4105.phase_check("four_bus_example_v1", ConnectionRequest(kind="ev", bus_id="benchmark_3", p_kw=4.6))


def test_endpoints(tmp_path):
    client = TestClient(create_app(tmp_path / "studies.sqlite3"))
    rise = client.post("/api/rules/voltage-change", json={"network_id": VILLAGE_ID, "request": {"kind": "pv", "bus_id": FAR, "p_kw": 10}})
    assert rise.status_code == 200 and rise.json()["applies"] is True
    phase = client.post("/api/phase", json={"network_id": VILLAGE_ID, "request": {"kind": "ev", "bus_id": FAR, "p_kw": 4.6}, "phases": 1})
    assert phase.status_code == 200 and phase.json()["rule"]["holds"] is True
    unknown_bus = client.post("/api/phase", json={"network_id": VILLAGE_ID, "request": {"kind": "ev", "bus_id": "home_999", "p_kw": 4.6}})
    assert unknown_bus.status_code == 422 and "not supported" in unknown_bus.json()["error"]["message"]
    assert client.post("/api/phase", json={"network_id": VILLAGE_ID, "request": {"bus_id": FAR}, "phases": 2}).status_code == 422
