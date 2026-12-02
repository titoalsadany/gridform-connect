"""Fix options are calculated, bounded and honest about options that do not hold."""
from fastapi.testclient import TestClient
from gridform import engine
from gridform.api import create_app
from gridform.fixes import fixes_for
from gridform.models import ConnectionRequest, StudyInput

HOLDS = "within_limits_all_samples"


def test_power_limit_is_the_largest_step_that_holds():
    out = fixes_for(ConnectionRequest(kind="ev", bus_id="house_5", p_kw=11))
    limit = next(f for f in out["fixes"] if f["key"] == "limit_power")
    assert limit["holds"] and 0.5 <= limit["p"] < 11
    def robustness(p):
        return engine.assess(StudyInput(request={"kind": "ev", "bus_id": "house_5", "p_kw": p}))["summary"]["robustness"]
    assert robustness(limit["p"]) == HOLDS
    assert robustness(round(limit["p"] + 0.1, 1)) != HOLDS


def test_reinforced_cable_is_a_separate_real_study():
    out = fixes_for(ConnectionRequest(kind="ev", bus_id="house_5", p_kw=11))
    fix = next(f for f in out["fixes"] if f["key"] == "reinforce")
    assert fix["network"] == "five_house_v1_reinforced" and len(fix["cases"]) == 6
    assert fix["hash"] != out["original"]["hash"]
    # the reinforced baseline differs from the original baseline: it must travel with the fix
    assert fix["base"]["last_1.0"]["V"][-1] > out["original"]["base"]["last_1.0"]["V"][-1]
    assert fix["holds"]


def test_options_that_do_not_hold_are_kept_and_sorted_last():
    out = fixes_for(ConnectionRequest(kind="ev", bus_id="house_5", p_kw=11))
    flags = [f["holds"] for f in out["fixes"]]
    assert flags == sorted(flags, reverse=True)
    dim = next(f for f in out["fixes"] if f["key"] == "dim")
    assert dim["p"] == 4.2 and dim["holds"] is False


def test_pv_request_gets_reactive_power_option_with_absorbing_sign():
    out = fixes_for(ConnectionRequest(kind="pv", bus_id="house_5", p_kw=30))
    fix = next(f for f in out["fixes"] if f["key"] == "reactive")
    assert fix["q"] < 0 and not any(f["key"] == "dim" for f in out["fixes"])


def test_request_that_holds_gets_no_fixes_and_api_validates(tmp_path):
    assert fixes_for(ConnectionRequest(kind="ev", bus_id="house_1", p_kw=3.7))["fixes"] == []
    client = TestClient(create_app(tmp_path / "s.sqlite3"))
    ok = client.post("/api/fixes", json={"request": {"kind": "pv", "bus_id": "house_2", "p_kw": 8}})
    assert ok.status_code == 200 and ok.json()["original"]["holds"] is True
    assert client.post("/api/fixes", json={"request": {"kind": "ev", "bus_id": "house_9", "p_kw": 1}}).status_code == 422


def test_the_tap_option_is_calculated_on_the_grid_with_the_repairs():
    """In a project with a second cable, the tap option is the cable and the tap together, not the tap on the bare grid."""
    from gridform.models import Measure, UncertaintySweep
    cable = Measure(kind="parallel_cable", to_bus="home_100")
    out = fixes_for(ConnectionRequest(kind="ev", bus_id="home_24", p_kw=22), network_id="simbench_rural3_v1", applied=(cable,),
                    sweep=UncertaintySweep(load_scale_min=0.8, load_scale_max=1.2, samples=2))
    tap = next(f for f in out["fixes"] if f["key"] == "tap")
    assert tap["measures"][0] == cable.model_dump(mode="json") and [m["kind"] for m in tap["measures"]] == ["parallel_cable", "tap_step"]
    cable_fix = next(f for f in out["fixes"] if f["key"] == "parallel_cable")
    assert cable_fix["measures"] == [cable.model_dump(mode="json"), {**cable.model_dump(mode="json"), "to_bus": "home_24"}]


def test_with_as_many_measures_as_a_study_takes_no_option_adds_one():
    from gridform.models import Measure, UncertaintySweep
    eight = (Measure(kind="transformer_size", sn_kva=630), *[Measure(kind="parallel_cable", to_bus=f"home_{i}") for i in range(1, 8)])
    out = fixes_for(ConnectionRequest(kind="ev", bus_id="home_24", p_kw=150), network_id="simbench_rural3_v1", applied=eight,
                    sweep=UncertaintySweep(load_scale_min=1.0, load_scale_max=1.0, samples=2))
    assert {f["key"] for f in out["fixes"]} == {"limit_power", "dim"}
