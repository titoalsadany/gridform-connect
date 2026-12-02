"""Growth scenarios: random EV adoption on the binding case, three strategies, real engine runs."""
from copy import deepcopy

import pytest
from fastapi.testclient import TestClient

from gridform import engine, growth
from gridform.api import create_app
from gridform.hosting import _binding_case
from gridform.models import Measure, StudyLimits
from gridform.network import URBAN_ID, VILLAGE_ID, connection_buses, study_profile
from gridform.reinforce import checked_costs


@pytest.fixture(scope="module")
def rural():
    return growth.scenarios(VILLAGE_ID, levels=(0.1, 0.3), seeds=2)


@pytest.fixture(scope="module")
def urban():
    return growth.scenarios(URBAN_ID, levels=(0.2, 0.5), seeds=2)


@pytest.fixture(scope="module")
def rural_fixed_seed():
    return growth.scenarios(VILLAGE_ID, seeds=1)


def binding(network_id):
    profile = study_profile(network_id)
    return _binding_case(network_id, "ev", profile)[0], StudyLimits(**profile["limits"])


def test_scenarios_run_on_both_benchmark_networks(rural, urban):
    for result, levels in ((rural, [0.1, 0.3]), (urban, [0.2, 0.5])):
        assert [row["level"] for row in result["levels"]] == levels
        assert result["chargers_per_level"] == {str(r["level"]): r["chargers"] for r in result["levels"]}
        for row in result["levels"]:
            assert set(row["strategies"]) == {"none", "dimming", "reinforce"}
            for summary in row["strategies"].values():
                assert 0 <= summary["holds_share"] <= 1
                assert summary["first_limit"] in growth.LIMIT_WORDS
                assert summary["worst_voltage_pu"]["min"] <= summary["worst_voltage_pu"]["median"] <= summary["worst_voltage_pu"]["max"]
        assert set(result["first_failing_level"]) == {"none", "dimming", "reinforce"}
        assert any("planning assumption, not a standard value" in a for a in result["assumptions"])
        assert any("Heat pumps are not modelled" in a for a in result["assumptions"])
        assert result["note"] == "Screening on a benchmark network. Engineering review required."
        assert 2 <= len(result["conclusions"]) <= 4
    # 118 homes on the village grid: 10 % is 12 chargers; the village breaks without action at 30 %.
    assert rural["chargers_per_level"] == {"0.1": 12, "0.3": 35}
    assert rural["levels"][1]["strategies"]["none"]["holds_share"] < 1
    assert rural["conclusions"][0].startswith(f"Without action the limits first break at {rural['first_failing_level']['none'] * 100:g} %")


def test_simultaneity_curve_is_the_stated_assumption():
    assert growth.simultaneity(1) == 1.0
    assert 0.2 <= growth.simultaneity(50) <= 0.3
    assert all(growth.simultaneity(n + 1) < growth.simultaneity(n) for n in range(1, 120))


def test_same_inputs_give_identical_output(rural):
    assert growth.scenarios(VILLAGE_ID, levels=(0.3, 0.1), seeds=2) == rural


def test_loading_rises_with_adoption_and_dimming_stays_below_full_power(rural_fixed_seed):
    rows = rural_fixed_seed["levels"]
    loading = [r["strategies"]["none"]["transformer_loading_percent"]["median"] for r in rows]
    assert loading == sorted(loading) and loading[0] < loading[-1]
    case, limits = binding(VILLAGE_ID)
    homes = connection_buses(VILLAGE_ID)
    for row in rows:
        full = growth._metrics(engine.solve_case(
            growth._with_chargers(case, growth._draw(homes, row["chargers"], 0), growth.CHARGER_KW), limits))
        dimmed = row["strategies"]["dimming"]
        assert dimmed["transformer_loading_percent"]["max"] <= full["transformer_loading_percent"]
        assert dimmed["max_line_loading_percent"]["max"] <= full["max_line_loading_percent"]


def test_solved_reinforcement_holds_when_rechecked_and_needs_every_round(rural):
    case, limits = binding(VILLAGE_ID)
    homes = connection_buses(VILLAGE_ID)
    costs = checked_costs()
    checked = 0
    for row in rural["levels"]:
        for run in row["strategies"]["reinforce"]["seeds"]:
            if not run["solved"] or run["rounds"] == 0:
                continue
            stressed = growth._with_chargers(case, growth._draw(homes, row["chargers"], run["seed"]), row["kw_per_charger"])
            reinforced = deepcopy(stressed)
            engine.apply_measures(reinforced, [Measure.model_validate(m) for m in run["measures"]])
            assert engine.solve_case(reinforced, limits)["within_limits"] is True
            assert engine.solve_case(stressed, limits)["within_limits"] is False
            assert growth.greedy(stressed, limits, costs, max_rounds=run["rounds"])["solved"] is True
            assert run["cost_eur"] > 0
            checked += 1
    assert checked >= 2
    assert any(run["rounds"] >= 2 for row in rural["levels"] for run in row["strategies"]["reinforce"]["seeds"])


def test_future_proof_fails_without_measures_and_improves_with_the_reinforcement(rural):
    bare = growth.future_proof(VILLAGE_ID, requests=[], measures=[], level=0.3, seeds=2)
    assert bare["holds_share"] < 1
    assert "limits break" in bare["verdict"]
    plan = rural["levels"][1]["strategies"]["reinforce"]["seeds"][0]["measures"]
    planned = growth.future_proof(VILLAGE_ID, requests=[], measures=plan, level=0.3, seeds=2)
    assert planned["holds_share"] > bare["holds_share"]
    assert planned["plan_cost_eur"] > 0


def test_future_proof_draws_growth_from_the_remaining_homes():
    request = {"kind": "ev", "bus_id": connection_buses(URBAN_ID)[0], "p_kw": 11}
    result = growth.future_proof(URBAN_ID, requests=[request], measures=[], level=0.5, seeds=1)
    assert result["chargers"] == round(0.5 * (len(connection_buses(URBAN_ID)) - 1))
    assert result["verdict"].startswith("With this plan")


def test_growth_routes_validate_bounds_and_answer_a_small_call(tmp_path):
    client = TestClient(create_app(tmp_path / "studies.sqlite3"))
    for body in ({"levels": [0]}, {"levels": [0.1] * 7}, {"network_id": "nowhere"}, {"seeds": 11}, {"charger_kw": 30}):
        assert client.post("/api/growth/scenarios", json=body).status_code == 422, body
    assert client.post("/api/growth/future-proof", json={"level": 0}).status_code == 422
    response = client.post("/api/growth/scenarios", json={"network_id": URBAN_ID, "levels": [0.1], "seeds": 1})
    assert response.status_code == 200
    assert response.json()["chargers_per_level"] == {"0.1": 5}
    response = client.post("/api/growth/future-proof", json={"network_id": URBAN_ID, "level": 0.1, "seeds": 1,
                                                             "measures": [{"kind": "tap_step", "steps": -1}]})
    assert response.status_code == 200
    assert response.json()["holds_share"] == 1


def test_greedy_names_why_it_stopped():
    case, limits = binding("five_house_v1")
    stressed = growth._with_chargers(case, connection_buses("five_house_v1"), 11)
    assert engine.solve_case(stressed, limits)["within_limits"] is False
    capped = growth.greedy(stressed, limits, checked_costs(), max_rounds=0)
    assert not capped["solved"] and capped["stop_reason"] == growth.MEASURE_LIMIT
    stuck = growth.greedy(stressed, limits, checked_costs())
    assert not stuck["solved"] and stuck["rounds"] < growth.MAX_ROUNDS
    assert stuck["stop_reason"] not in (None, growth.MEASURE_LIMIT) and stuck["stop_reason"].startswith("no ")


def test_future_proof_with_an_unpriced_transformer_is_a_422(tmp_path):
    client = TestClient(create_app(tmp_path / "studies.sqlite3"))
    response = client.post("/api/growth/future-proof", json={"network_id": "five_house_v1", "level": 0.1, "seeds": 1,
                                                             "measures": [{"kind": "transformer_size", "sn_kva": 250}]})
    assert response.status_code == 422 and "250 kVA" in response.json()["error"]["message"]
