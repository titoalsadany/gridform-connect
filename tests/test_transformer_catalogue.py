"""A transformer_size measure installs a real catalogue unit (data/equipment.json), not a rescaled copy of the old one."""
import math

import pandapower as pp
import pandapower.networks as pn
import pytest

from gridform import engine, health, planner, reinforce
from gridform.imports import import_network
from gridform.models import ConnectionRequest, Measure, StudyInput
from gridform.network import NETWORK_IDS, build_network

URBAN = "simbench_urban6_v1"      # 630 kVA 20/0.4 kV station


def _swap(net, kva):
    engine.apply_measures(net, [Measure(kind="transformer_size", sn_kva=kva)])
    return net


def _solve(net):
    pp.runpp(net, **engine.solver_settings(net))
    return net


def test_catalogue_covers_every_standard_size_of_every_bundled_network():
    ratios = {(float(t.vn_hv_kv), float(t.vn_lv_kv)) for n in NETWORK_IDS for _, t in build_network(n).trafo.iterrows()}
    assert ratios == {(20.0, 0.4), (10.0, 0.4)}
    for hv, lv in ratios:
        for kva in reinforce.STANDARD_KVA:
            unit = engine.catalogue_transformer(kva, hv, lv)
            assert unit["source"].strip()
            assert 0 < unit["vkr_percent"] < unit["vk_percent"]
            assert unit["pfe_kw"] > 0 and unit["i0_percent"] > 0
            assert unit["tap"]["min"] <= unit["tap"]["neutral"] <= unit["tap"]["max"]
    for unit in engine.EQUIPMENT["transformers"]:
        assert unit["source"].strip()


def test_ecodesign_units_carry_the_tier_2_loss_limits():
    # Regulation (EU) 548/2014 Annex I Table I.1, Tier 2: Pk 6000 W / P0 585 W (800 kVA), 7600 W / 693 W (1000 kVA).
    for kva, pk_w, p0_w in ((800, 6000, 585), (1000, 7600, 693)):
        for hv in (20.0, 10.0):
            unit = engine.catalogue_transformer(kva, hv, 0.4)
            assert unit["vkr_percent"] == pytest.approx(pk_w / (kva * 1000) * 100)
            assert unit["pfe_kw"] == pytest.approx(p0_w / 1000)
            assert unit["vk_percent"] == 6.0


def test_unknown_size_is_not_a_possible_measure():
    with pytest.raises(ValueError, match="No catalogue transformer for 500 kVA 20/0.4 kV"):
        engine.catalogue_transformer(500, 20.0, 0.4)
    net = build_network(URBAN)
    net.trafo["vn_hv_kv"] = 30.0
    with pytest.raises(ValueError, match="No catalogue transformer for 800 kVA 30/0.4 kV"):
        _swap(net, 800)


def test_swap_630_to_800_installs_the_catalogue_unit():
    old = build_network(URBAN).trafo.iloc[0]
    assert old.sn_mva == 0.63
    new = _swap(build_network(URBAN), 800).trafo.iloc[0]
    unit = engine.catalogue_transformer(800, 20.0, 0.4)
    assert new.sn_mva == pytest.approx(0.8)
    for field in ("vk_percent", "vkr_percent", "pfe_kw", "i0_percent"):
        assert new[field] == pytest.approx(unit[field]), field
    # The old unit's losses are not carried over.
    assert new.vkr_percent != pytest.approx(old.vkr_percent)
    assert new.pfe_kw != pytest.approx(old.pfe_kw)
    # Same tap changer range: the position is kept; the phase shift is the station's.
    assert (new.tap_min, new.tap_max, new.tap_step_percent, new.tap_pos) == (-2, 2, 2.5, old.tap_pos)
    assert new.shift_degree == old.shift_degree


def test_tap_position_outside_the_new_range_is_clamped_to_it():
    net = build_network(URBAN)
    net.trafo[["tap_max", "tap_pos"]] = [4, 3]
    assert _swap(net, 800).trafo.tap_pos.iloc[0] == 2      # three steps above neutral; the new unit has two
    net = build_network("five_house_v1")          # no tap changer in the model
    assert math.isnan(net.trafo.tap_pos.iloc[0])
    new = _swap(net, 250).trafo.iloc[0]
    assert (new.tap_pos, new.tap_min, new.tap_max, new.tap_changer_type) == (0, -2, 2, "Ratio")


def test_swap_engineering_sanity_loading_voltage_and_losses():
    before = _solve(build_network(URBAN))
    after = _solve(_swap(build_network(URBAN), 800))
    tb, ta = before.res_trafo.iloc[0], after.res_trafo.iloc[0]
    assert tb.loading_percent > 20                      # a meaningful load on the station
    # Same load, larger unit: loading falls by about 630/800 (the current itself barely changes).
    assert ta.loading_percent / tb.loading_percent == pytest.approx(630 / 800, rel=0.01)

    # The 800 kVA unit, from its documents and not from the code: Ecodesign Tier 2 (EU 548/2014 Table I.1)
    # Pk 6000 W, P0 585 W; uk 6 %. The old shortcut kept the 630 kVA unit's 1.65 kW and vkr 1.095 %.
    pk_kw, p0_kw, vk, vkr = 6.0, 0.585, 6.0, 6.0 / 800 * 100
    trafo = after.trafo.iloc[0]
    # Transformer losses are the no-load losses plus the load losses at this loading: P = P0 v^2 + Pk (I/In)^2.
    vm_hv = float(after.res_bus.vm_pu.at[trafo.hv_bus])
    expected_kw = p0_kw * vm_hv ** 2 + pk_kw * (ta.loading_percent / 100) ** 2
    assert ta.pl_mw * 1000 == pytest.approx(expected_kw, rel=0.03)

    # Voltage across the transformer follows the new series impedance: dV ~ (P R + Q X) / V on a 1 MVA base.
    r = vkr / 100 / 0.8
    x = math.sqrt(vk ** 2 - vkr ** 2) / 100 / 0.8
    vm_lv = float(after.res_bus.vm_pu.at[trafo.lv_bus])
    drop = vm_hv - vm_lv
    estimate = (ta.p_hv_mw * r + ta.q_hv_mvar * x) / vm_hv
    assert drop == pytest.approx(estimate, rel=0.1, abs=2e-4)
    # A larger unit with the same vk % has a lower impedance in ohms: the LV busbar voltage drops less.
    lv_before = float(before.res_bus.vm_pu.at[before.trafo.lv_bus.iloc[0]])
    assert drop < float(before.res_bus.vm_pu.at[before.trafo.hv_bus.iloc[0]]) - lv_before


def _lv_voltage(net):
    return float(_solve(net).res_bus.vm_pu.at[net.trafo.lv_bus.iloc[0]])


def _tap_effect(tap, kva=None):
    """LV busbar voltage at the tap setting minus at the neutral position: the tap's effect without the impedance's."""
    def station(neutral_position):
        net = build_network(URBAN)
        for field, value in tap.items():
            net.trafo[field] = value
        if kva is not None:
            _swap(net, kva)
        if neutral_position:
            net.trafo["tap_pos"] = net.trafo.tap_neutral
        return net
    at_tap = station(False)
    return at_tap.trafo.tap_pos.iloc[0], _lv_voltage(at_tap) - _lv_voltage(station(True))


def test_tap_offset_from_a_non_zero_neutral_is_kept():
    # Uploaded station: neutral 3, range 1..5, position 2, one step below neutral (raises the LV voltage one step).
    tap = {"tap_neutral": 3, "tap_min": 1, "tap_max": 5, "tap_pos": 2}
    old_pos, before = _tap_effect(tap)
    new_pos, after = _tap_effect(tap, 800)
    assert (old_pos, new_pos) == (2, -1)            # not position 2, which is two steps above the new neutral
    assert before > 0.02 and after == pytest.approx(before, rel=0.05)


def test_tap_offset_changes_sign_when_the_tap_changer_moves_to_the_other_side():
    # LV-side tap one step up raises the LV voltage; on the new HV-side changer that is one step down.
    tap = {"tap_side": "lv", "tap_pos": 1}
    _, before = _tap_effect(tap)
    new_pos, after = _tap_effect(tap, 800)
    assert new_pos == -1
    assert before > 0.02 and after == pytest.approx(before, rel=0.1)


def test_tap_offset_counts_in_the_new_step_size():
    net = build_network(URBAN)
    net.trafo[["tap_step_percent", "tap_min", "tap_max", "tap_pos"]] = [1.25, -8, 8, -3]     # -3.75 %
    assert _swap(net, 800).trafo.tap_pos.iloc[0] == -2                                       # closest: -5 %, not -2.5 %


def test_missing_tap_data_starts_the_new_unit_at_neutral():
    net = build_network(URBAN)
    net.trafo[["tap_neutral", "tap_pos"]] = [float("nan"), 1]
    assert _swap(net, 800).trafo.tap_pos.iloc[0] == 0
    net = build_network(URBAN)
    net.trafo["tap_pos"] = float("nan")
    assert _swap(net, 800).trafo.tap_pos.iloc[0] == 0


@pytest.fixture(scope="module")
def grid_21kv():
    """An uploaded village grid at 21/0.4 kV, a ratio the catalogue does not have, loaded so that it needs repairs."""
    net = pn.create_kerber_dorfnetz()
    net.bus.loc[int(net.trafo.hv_bus.iloc[0]), "vn_kv"] = 21.0
    net.trafo["vn_hv_kv"] = 21.0
    net.load["p_mw"] *= 6
    network_id, _ = import_network(pp.to_json(net).encode(), "dorf_21kv.json")
    assert build_network(network_id).trafo.vn_hv_kv.iloc[0] == 21.0
    return network_id


def test_no_transformer_option_without_a_catalogue_unit_for_the_ratio(grid_21kv):
    net = build_network(grid_21kv)
    assert not engine.catalogue_covers(net, 630) and engine.catalogue_covers(build_network(URBAN), 630)
    out = reinforce.options(grid_21kv, ConnectionRequest(kind="ev", bus_id="home_5", p_kw=200))
    assert out["options"] and not any(o["key"] == "transformer_size" for o in out["options"])
    assert {"key": "transformer_size", "reason": "No catalogue unit for this voltage ratio."} in out["skipped"]


def test_grid_health_and_planner_skip_the_swap_without_a_catalogue_unit(grid_21kv):
    out = health.grid_health(grid_21kv)
    assert not out["baseline"]["holds"] and out["options"]           # the repair options were looked for
    assert not any("transformer_size" in o["key"] for o in out["options"])
    plan = planner.solve(grid_21kv, [{"id": "A", "request": {"kind": "ev", "bus_id": "home_5", "p_kw": 200}}])
    assert not any(m["kind"] == "transformer_size" for m in plan["measures"])


def test_study_hash_covers_the_equipment_catalogue(monkeypatch):
    study = StudyInput()
    first = engine.assess(study)["provenance"]
    assert first["equipment_digest"] == engine.EQUIPMENT_DIGEST and first["engine_version"] == engine.__version__
    monkeypatch.setattr(engine, "EQUIPMENT_DIGEST", "0" * 64)       # another catalogue content
    second = engine.assess(study)["provenance"]
    assert second["equipment_digest"] == "0" * 64
    assert second["study_hash"] != first["study_hash"]
