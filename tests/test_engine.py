from copy import deepcopy
import json

import pandapower as pp
import pandas as pd
import pytest
from pandapower.powerflow import LoadflowNotConverged

import gridform.engine as engine
from gridform.models import StudyInput, StudyLimits
from gridform.network import build_network


@pytest.fixture(scope="module")
def ev_result():
    return engine.assess(StudyInput())


def test_conservation_and_explicit_results(ev_result):
    assert ev_result["status"] == "ok"
    assert len(ev_result["cases"]) == 6
    for case in ev_result["cases"]:
        for phase in ("baseline", "proposed"):
            result = case[phase]
            assert len(result["buses"]) == 7
            assert len(result["lines"]) == 5
            assert len(result["transformers"]) == 1
            balance = result["power_balance"]
            residual = balance["source_kw"] + balance["generation_kw"] - balance["load_kw"] - balance["loss_kw"]
            assert abs(residual) < 1e-5  # 0.01 W residual at 1e-10 MVA solver tolerance
            assert balance["residual_kw"] == pytest.approx(residual, abs=1e-12)
            assert result["within_limits"] == (len(result["violations"]) == 0)


def test_ev_lowers_connection_voltage_and_uses_kw_units(ev_result):
    for case in ev_result["cases"]:
        assert case["delta"]["bus_voltage_pu"]["house_5"] < 0
        assert case["proposed"]["power_balance"]["load_kw"] - case["baseline"]["power_balance"]["load_kw"] == pytest.approx(11)


def test_pv_raises_voltage_only_in_generation_scenario():
    result = engine.assess(StudyInput(request={"kind": "pv", "p_kw": 11}))
    for case in result["cases"]:
        if case["scenario"] == "high_generation":
            assert case["delta"]["bus_voltage_pu"]["house_5"] > 0
            assert case["proposed"]["power_balance"]["generation_kw"] - case["baseline"]["power_balance"]["generation_kw"] == pytest.approx(11)
        else:
            assert case["delta"]["bus_voltage_pu"]["house_5"] == pytest.approx(0, abs=1e-12)


def test_solver_does_not_mutate_caller_network():
    network = build_network()
    original = deepcopy(network)
    engine.solve_case(network)
    for table in ("bus", "line", "trafo", "load", "sgen", "res_bus", "res_line", "res_trafo"):
        pd.testing.assert_frame_equal(network[table], original[table])


def test_repeat_assessment_is_identical_without_duplicate_requests(ev_result):
    repeated = engine.assess(StudyInput())
    assert repeated == ev_result
    json.dumps(repeated, allow_nan=False)
    changed = engine.assess(StudyInput(request={"p_kw": 0}))
    assert changed["provenance"]["study_hash"] != ev_result["provenance"]["study_hash"]
    for case in changed["cases"]:
        assert case["baseline"]["within_limits"] == case["proposed"]["within_limits"]
        # Adding a zero PQ element can change floating-point summation order.
        # Compare physical deltas, rather than requiring bitwise equality.
        for metric in case["delta"].values():
            assert all(abs(value) < 1e-9 for value in metric.values())
        assert case["baseline"]["power_balance"] == pytest.approx(
            case["proposed"]["power_balance"], abs=1e-9)


@pytest.mark.parametrize("request_kw,expected", [
    (0, "within_limits_all_samples"), (5, "mixed_across_samples"),
    (11, "violation_all_samples"),
])
def test_sample_classification_uses_all_scenarios_for_each_demand(request_kw, expected):
    result = engine.assess(StudyInput(request={"p_kw": request_kw}))
    assert result["summary"]["robustness"] == expected
    if request_kw == 11:
        # A passing generation scenario must not turn a failing demand case
        # into a misleading "mixed uncertainty" classification.
        assert any(c["proposed"]["within_limits"] for c in result["cases"])
        assert not any(s["within_limits"] for s in result["summary"]["sample_verdicts"])


def test_baseline_violations_remain_visible():
    result = engine.assess(StudyInput(request={"p_kw": 0}, limits={"min_voltage_pu": 0.999}))
    assert any(c["baseline"]["violations"] for c in result["cases"])
    for case in result["cases"]:
        assert case["baseline"]["violations"] == case["proposed"]["violations"]


@pytest.mark.parametrize("damage", ["island", "rating", "nan", "unknown_bus", "zero_impedance"])
def test_bad_network_cannot_produce_pass(damage):
    net = build_network()
    if damage == "island":
        pp.create_bus(net, vn_kv=0.4, name="island")
    elif damage == "rating":
        net.line.loc[0, "max_i_ka"] = 0
    elif damage == "nan":
        net.line.loc[0, "length_km"] = float("nan")
    elif damage == "unknown_bus":
        net.load.loc[0, "bus"] = 999
    elif damage == "zero_impedance":
        net.line.loc[0, ["r_ohm_per_km", "x_ohm_per_km"]] = 0
    result = engine.solve_case(net)
    assert result["status"] == "error"
    assert result["within_limits"] is None
    assert "buses" not in result


def test_nonconvergence_cannot_produce_assessment_pass(monkeypatch):
    def fail(*args, **kwargs):
        raise LoadflowNotConverged("Injected numerical failure")
    monkeypatch.setattr(engine.pp, "runpp", fail)
    result = engine.assess(StudyInput())
    assert result["status"] == "error"
    assert result["summary"]["robustness"] == "indeterminate"
    assert all(s["within_limits"] is None for s in result["summary"]["sample_verdicts"])
    assert all(c["delta"] is None for c in result["cases"])
