"""SimBench future scenarios (2024, 2034), all six study cases and the devices per bus."""
import pytest

from gridform import engine
from gridform.models import StudyInput, StudyLimits, UncertaintySweep
from gridform.network import (SIMBENCH, build_network, day_profiles, device_kind, snapshot_meta, study_profile,
                              topology, year_profiles)

FUTURE = ("simbench_rural3_2024_v1", "simbench_rural3_2034_v1", "simbench_urban6_2024_v1", "simbench_urban6_2034_v1")
CASES = {"hL": "high_demand", "n1": "n1_high_demand", "hW": "high_wind", "hPV": "high_demand_high_pv",
         "lW": "low_demand_high_wind", "lPV": "high_generation"}


def _ev(network_id, bus, kw):
    profile = study_profile(network_id)
    return engine.assess(StudyInput(network_id=network_id, limits=StudyLimits(**profile["limits"]),
                                    uncertainty=UncertaintySweep(**profile["sweep"]),
                                    request={"kind": "ev", "bus_id": bus, "p_kw": kw}))


@pytest.mark.parametrize("network_id", FUTURE)
def test_future_snapshots_load_solve_and_keep_todays_grid(network_id):
    net, today = build_network(network_id), build_network(network_id.replace("_2024", "").replace("_2034", ""))
    assert engine.solve_case(net)["status"] == "ok"
    assert list(net.bus.name) == list(today.bus.name) and net.line[["from_bus", "to_bus", "length_km"]].equals(
        today.line[["from_bus", "to_bus", "length_km"]])
    meta = snapshot_meta(network_id)
    assert meta["scenario"]["year"] == int(network_id.split("_")[2]) and set(meta["loadcases"]) == set(CASES)
    assert set(net.load.profile) <= set(day_profiles(network_id)["days"]["winter"]["load"])
    assert year_profiles(network_id)["steps"] == 35136
    assert SIMBENCH[network_id]["name"].endswith(f"· {meta['scenario']['year']} scenario")


def test_device_counts_of_the_2034_village_match_simbench():
    counts = topology("simbench_rural3_2034_v1")["device_counts"]
    # 1-LV-rural3--2-sw: 153 loads (113 H0, 14 Air + 4 Soil, 14 HLS + 3 APLS, 5 G), 27 PV, 16 batteries
    assert counts == {"household": 113, "ev": 17, "heat_pump": 18, "pv": 27, "battery": 16, "other": 5}
    assert topology("simbench_rural3_2034_v1")["totals"]["customers"] == 118


@pytest.mark.parametrize("network_id", ("simbench_rural3_v1", "simbench_urban6_v1") + FUTURE)
def test_device_counts_match_the_simbench_source(network_id):
    sb = pytest.importorskip("simbench")
    meta = snapshot_meta(network_id)
    src = sb.get_simbench_net(meta["source_code"])
    expected = {"household": 0, "ev": 0, "heat_pump": 0, "pv": len(src.sgen), "battery": len(src.storage), "other": 0}
    for profile in src.load.profile:
        expected[device_kind(profile)] += 1
    assert topology(network_id)["device_counts"] == expected


def test_every_bus_lists_its_devices_and_todays_networks_have_households_and_pv():
    village = topology("simbench_rural3_v1")
    home = next(b for b in village["buses"] if b["id"] == "home_24")
    assert [d["kind"] for d in home["devices"]] == ["household", "pv"] and home["devices"][1]["profile"] == "PV1"
    assert village["device_counts"]["pv"] == 17 and village["device_counts"]["ev"] == 0
    future = topology("simbench_rural3_2034_v1")
    devices = [d for b in future["buses"] for d in b["devices"]]
    assert all(d["source"] == "simbench" and d["p_kw"] > 0 and d["profile"] for d in devices)
    assert all(d["e_kwh"] > 0 for d in devices if d["kind"] == "battery")
    assert all("e_kwh" not in d for d in devices if d["kind"] != "battery")
    for bus in future["buses"]:
        assert bus["load_kw"] == pytest.approx(sum(d["p_kw"] for d in bus["devices"] if d["kind"] not in ("pv", "battery")), abs=0.05)
    assert topology("five_house_v1")["device_counts"] == {} and topology("five_house_v1")["buses"][0]["devices"] == []


def test_profile_names_map_to_device_kinds():
    assert [device_kind(p) for p in ("H0-A", "HLS_A_11.0", "APLS_B_11.0", "Air_Parallel_1", "Soil_Alternative_2", "G1-C")] == \
        ["household", "ev", "ev", "heat_pump", "heat_pump", "other"]


@pytest.mark.parametrize("network_id", ("simbench_rural3_v1", "simbench_rural3_2034_v1"))
def test_operating_cases_are_the_six_simbench_study_cases_with_their_factors(network_id):
    profile, cases = study_profile(network_id), snapshot_meta(network_id)["loadcases"]
    scenarios = profile["scenarios"]
    assert [s["id"] for s in scenarios[:2]] == ["high_demand", "high_generation"]      # callers pick these two by position
    assert {s["simbench_case"]: s["id"] for s in scenarios} == CASES
    for s in scenarios:
        case = cases[s["simbench_case"]]
        assert (s["load_scale"], s.get("q_load_scale", s["load_scale"]), s["pv_scale"], s["source_vm_pu"]) == pytest.approx(
            (case["pload"], case["qload"], case["PV_p"], case["Slack_vm"]), abs=1e-6)
        assert s["label"] and s["description"].startswith(f"SimBench case {s['simbench_case']}:")
    assert profile["sweep"] == {"load_scale_min": 0.7, "load_scale_max": 0.9, "samples": 3}


def test_the_2034_village_runs_every_case_and_its_future_devices_take_the_margin():
    today, future = _ev("simbench_rural3_v1", "home_24", 22), _ev("simbench_rural3_2034_v1", "home_24", 22)
    assert {c["scenario"] for c in future["cases"]} == set(CASES.values()) and len(future["cases"]) == 18
    assert today["summary"]["robustness"] == "mixed_across_samples"
    assert future["summary"]["robustness"] == "violation_all_samples"
    by = {(c["scenario"], c["load_multiplier"]): c for c in future["cases"]}
    assert by[("n1_high_demand", 0.9)]["proposed"] == by[("high_demand", 0.9)]["proposed"]   # same factors as hL
    # the 2034 chargers and heat pumps load the 400 kVA transformer beyond its rating in hL
    assert by[("high_demand", 0.9)]["baseline"]["transformers"][0]["loading_percent"] > 100
    today_hl = next(c for c in today["cases"] if c["scenario"] == "high_demand" and c["load_multiplier"] == 0.9)
    assert today_hl["baseline"]["transformers"][0]["loading_percent"] < 100
