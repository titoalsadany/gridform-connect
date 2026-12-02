"""Reinforcement options are real engine runs, priced from editable planning assumptions."""
import json

import pytest
from fastapi.testclient import TestClient

from gridform import engine, reinforce
from gridform.api import create_app
from gridform.models import ConnectionRequest, Measure, StudyInput, StudyLimits, UncertaintySweep
from gridform.network import URBAN_ID, VILLAGE_ID, build_network, path_lines, study_profile
from gridform.validation import _far_home

HOLDS = "within_limits_all_samples"
FAR = _far_home(VILLAGE_ID)[0]["id"]
URBAN_EXISTING = tuple(ConnectionRequest(kind="ev", bus_id=f"home_{b}", p_kw=22) for b in (34, 33, 32, 31, 30))


@pytest.fixture(scope="module")
def village():
    return reinforce.options(VILLAGE_ID, ConnectionRequest(kind="ev", bus_id=FAR, p_kw=22))


@pytest.fixture(scope="module")
def urban():
    return reinforce.options(URBAN_ID, ConnectionRequest(kind="ev", bus_id="home_29", p_kw=22), existing=URBAN_EXISTING)


def fresh(network_id, option, existing=()):
    profile = study_profile(network_id)
    return engine.assess(StudyInput(network_id=network_id, existing=existing, measures=option["measures"],
                                    request={"kind": "ev", "bus_id": option["_bus"], "p_kw": option["delivered_kw"]},
                                    limits=StudyLimits(**profile["limits"]), uncertainty=UncertaintySweep(**profile["sweep"])))


def test_every_holds_flag_matches_an_independent_engine_run(village, urban):
    assert not village["request_fits_already"] and any(o["holds"] for o in village["options"])
    assert village["cheapest_holding"] == village["options"][0]["key"]
    # the village options all hold; the urban case adds options that do not
    assert not all(o["holds"] for o in urban["options"])
    for network_id, out, bus, existing in ((VILLAGE_ID, village, FAR, ()), (URBAN_ID, urban, "home_29", URBAN_EXISTING)):
        for option in out["options"]:
            result = fresh(network_id, {**option, "_bus": bus}, existing)
            assert option["holds"] == (result["summary"]["robustness"] == HOLDS), option["key"]
            assert option["study_hash"] == result["provenance"]["study_hash"]
    flags = [o["holds"] for o in village["options"]]
    assert flags == sorted(flags, reverse=True)
    held = [o["cost_eur"] for o in village["options"] if o["holds"]]
    assert held == sorted(held)
    assert all("not an official price" in a for a in village["assumptions"][:len(reinforce.COSTS)])


def test_cable_cost_is_route_length_times_unit_cost(village):
    net = build_network(VILLAGE_ID)
    metres = round(float(net.line.length_km.loc[path_lines(net, FAR)].sum()) * 1000, 1)
    cable = next(o for o in village["options"] if o["key"] == "parallel_cable")
    assert cable["cost_breakdown"] == [{"item": "Second cable including civil works", "quantity": metres, "unit": "m",
                                        "unit_cost_eur": 120, "eur": round(metres * 120, 2)}]
    assert cable["cost_eur"] == round(metres * 120, 2)
    doubled = reinforce.options(VILLAGE_ID, ConnectionRequest(kind="ev", bus_id=FAR, p_kw=22), costs={"cable_eur_per_m": 240})
    assert doubled["costs"]["cable_eur_per_m"] == 240
    assert next(o for o in doubled["options"] if o["key"] == "parallel_cable")["cost_eur"] == pytest.approx(2 * cable["cost_eur"], rel=1e-12)
    for bad in ({"cable_eur_per_m": -1}, {"cable_eur_per_m": 1e9}, {"cable_eur_per_m": float("nan")}, {"made_up": 1}):
        with pytest.raises(ValueError):
            reinforce.options(VILLAGE_ID, ConnectionRequest(kind="ev", bus_id=FAR, p_kw=22), costs=bad)


def test_request_that_already_fits_gets_no_options():
    near = _far_home(VILLAGE_ID)[1]["id"]
    out = reinforce.options(VILLAGE_ID, ConnectionRequest(kind="ev", bus_id=near, p_kw=3.7))
    assert out["request_fits_already"] is True and out["options"] == [] and out["reason"]
    assert out["cheapest_holding"] is None


def test_studies_without_the_new_measure_are_unchanged():
    stored = json.load(open("examples/ev_result.json"))
    study = StudyInput.model_validate(json.load(open("examples/ev_request.json")))
    result = engine.assess(study)
    # Rebuild the historical hash with the original runtime and engine version,
    # omitting the empty measures field introduced after that example.
    payload = {k: v for k, v in result["provenance"].items() if k != "study_hash"}
    assert payload["input"].pop("measures") == []
    assert payload.pop("equipment_digest") == engine.EQUIPMENT_DIGEST     # added to the hash in 0.7.0
    payload.update({k: stored["provenance"][k] for k in ("numpy_version", "python_version", "engine_version")})
    assert engine._hash(payload) == stored["provenance"]["study_hash"]
    for case, old in zip(result["cases"], stored["cases"]):
        assert case["proposed"]["transformers"][0]["loading_percent"] == pytest.approx(
            old["proposed"]["transformers"][0]["loading_percent"], abs=1e-9)
    assert Measure(kind="tap_step", steps=-1).model_dump(mode="json") == {"kind": "tap_step", "steps": -1, "to_bus": None}
    bigger = engine.assess(study.model_copy(update={"measures": (Measure(kind="transformer_size", sn_kva=250),)}))
    for case, old in zip(bigger["cases"], result["cases"]):
        assert case["proposed"]["transformers"][0]["loading_percent"] < 0.6 * old["proposed"]["transformers"][0]["loading_percent"]


def test_section_cable_doubles_only_the_lines_between_its_ends():
    net = build_network(URBAN_ID)
    route = path_lines(net, "home_29")
    engine.apply_measures(net, [Measure(kind="parallel_cable", to_bus="home_29", from_bus="home_22")])
    assert set(net.line.index[net.line.parallel == 2]) == set(route[1:])
    with pytest.raises(ValueError):
        engine.apply_measures(build_network(URBAN_ID), [Measure(kind="parallel_cable", to_bus="home_22", from_bus="home_29")])


def test_urban_cable_limit_is_solved_by_a_cable_not_by_the_tap(urban):
    keys = {o["key"]: o for o in urban["options"]}
    assert urban["original"]["binding"]["kind"] == "line_loading"
    assert keys["tap_step"]["holds"] is False
    section, full = keys["parallel_cable_section"], keys["parallel_cable"]
    assert section["holds"] and full["holds"] and section["cost_eur"] < full["cost_eur"]
    assert urban["cheapest_full_power"] == "parallel_cable_section"
    assert section["measures"] == [{"kind": "parallel_cable", "steps": 0, "to_bus": "node_3"}]


def test_endpoint_runs_and_rejects_negative_costs(tmp_path):
    client = TestClient(create_app(tmp_path / "s.sqlite3"))
    near = _far_home(VILLAGE_ID)[1]["id"]
    ok = client.post("/api/reinforce", json={"network_id": VILLAGE_ID, "request": {"kind": "ev", "bus_id": near, "p_kw": 3.7},
                                             "costs": {"cable_eur_per_m": 150}})
    assert ok.status_code == 200
    assert ok.json()["request_fits_already"] is True and ok.json()["costs"]["cable_eur_per_m"] == 150
    bad = client.post("/api/reinforce", json={"network_id": VILLAGE_ID, "request": {"kind": "ev", "bus_id": FAR, "p_kw": 22},
                                              "costs": {"cable_eur_per_m": -5}})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "invalid_input"


def test_a_grid_with_as_many_measures_as_a_study_takes_skips_the_options_that_add_one():
    """With eight grid measures applied, an option that would be a ninth is skipped, not a 422 for the whole call."""
    eight = [Measure(kind="transformer_size", sn_kva=630), Measure(kind="tap_step", steps=-1),
             *[Measure(kind="parallel_cable", to_bus=f"home_{i}") for i in range(1, 7)]]
    out = reinforce.options(VILLAGE_ID, ConnectionRequest(kind="ev", bus_id="home_24", p_kw=150), applied=eight,
                            sweep=UncertaintySweep(load_scale_min=1.0, load_scale_max=1.0, samples=2))
    skipped = {s["key"]: s["reason"] for s in out["skipped"]}
    assert {"parallel_cable", "transformer_size"} <= set(skipped) and "most one study takes" in skipped["parallel_cable"]
    assert {o["key"] for o in out["options"]} == {"limit_power", "dim_14a"}
