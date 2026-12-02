"""The grid before a request is solved once per grid state and reused; reuse never changes or shares results."""
from gridform import engine

NET = "five_house_v1"


def _study(bus="house_5", measures=()):
    return {"network_id": NET, "request": {"bus_id": bus, "kind": "ev", "p_kw": 11}, "measures": list(measures)}


def _count_solves(monkeypatch):
    calls = []
    real = engine.solve_case
    monkeypatch.setattr(engine, "solve_case", lambda *a, **k: calls.append(1) or real(*a, **k))
    return calls


def test_baseline_is_solved_once_for_requests_on_the_same_grid(monkeypatch):
    engine._BASELINES.clear()
    calls = _count_solves(monkeypatch)
    first = engine.assess(_study("house_5"))
    runs = len({(c["scenario"], c["load_multiplier"]) for c in first["cases"]})
    solved_first = len(calls)
    second = engine.assess(_study("house_3"))
    assert len(calls) - solved_first < solved_first          # the second request reuses the grid without it
    assert [c["baseline"] for c in first["cases"]] == [c["baseline"] for c in second["cases"]]
    assert runs > 0


def test_a_changed_grid_is_not_served_from_the_cache():
    engine._BASELINES.clear()
    plain = engine.assess(_study())
    tapped = engine.assess(_study(measures=[{"kind": "parallel_cable", "to_bus": "house_5"}]))
    assert plain["cases"][0]["baseline"]["buses"] != tapped["cases"][0]["baseline"]["buses"]


def test_cached_results_are_independent_copies():
    engine._BASELINES.clear()
    expected = engine.assess(_study())["cases"][0]["baseline"]["buses"][0]["vm_pu"]     # solved and stored
    for _ in range(2):                                                                    # both served from the cache
        hit = engine.assess(_study())
        assert hit["cases"][0]["baseline"]["buses"][0]["vm_pu"] == expected
        hit["cases"][0]["baseline"]["buses"][0]["vm_pu"] = -1.0


def test_other_existing_devices_or_limits_are_not_served_from_the_cache():
    engine._BASELINES.clear()
    plain = engine.assess(_study())["cases"][0]["baseline"]
    with_ev = engine.assess({**_study(), "existing": [{"bus_id": "house_4", "kind": "ev", "p_kw": 11}]})["cases"][0]["baseline"]
    strict = engine.assess({**_study(), "limits": {"min_voltage_pu": 0.97}})["cases"][0]["baseline"]
    assert plain["buses"] != with_ev["buses"]
    assert plain["within_limits"] != strict["within_limits"] or plain["violations"] != strict["violations"]
