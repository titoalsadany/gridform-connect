"""Independent closed-form oracle for one restricted balanced AC circuit.

This checks solver conventions/units; it is not cross-solver validation.
"""
import math

import pandapower as pp
import pytest
from gridform.engine import solve_case


@pytest.mark.parametrize("load_kw", [0, 15, 30])
def test_resistive_two_bus_against_exact_high_voltage_solution(load_kw):
    net = pp.create_empty_network(f_hz=50)
    source = pp.create_bus(net, vn_kv=0.4, name="source")
    load_bus = pp.create_bus(net, vn_kv=0.4, name="load")
    pp.create_ext_grid(net, source, vm_pu=1.0)
    resistance_ohm = 0.1
    pp.create_line_from_parameters(net, source, load_bus, length_km=1,
        r_ohm_per_km=resistance_ohm, x_ohm_per_km=0,
        c_nf_per_km=0, max_i_ka=1)
    pp.create_load(net, load_bus, p_mw=load_kw / 1000, q_mvar=0)
    # Flat initialization avoids a DC initializer, which divides by X=0.
    pp.runpp(net, algorithm="nr", init="flat", tolerance_mva=1e-10, numba=False)

    # Per-phase V_s = 400/sqrt(3), P_phi = P_total/3.
    # V_s = V_r + R I and P_phi = V_r I imply
    # V_r^2 - V_s V_r + R P_phi = 0. Use the normal high-V root.
    vs = 400 / math.sqrt(3)
    p_phase = load_kw * 1000 / 3
    vr = (vs + math.sqrt(vs * vs - 4 * resistance_ohm * p_phase)) / 2
    current_a = p_phase / vr
    expected_loss_mw = 3 * current_a ** 2 * resistance_ohm / 1e6
    assert net.res_bus.loc[load_bus, "vm_pu"] == pytest.approx(vr / vs, abs=1e-8)
    assert net.res_line.loc[0, "i_ka"] == pytest.approx(current_a / 1000, abs=1e-8)
    assert net.res_line.loc[0, "pl_mw"] == pytest.approx(expected_loss_mw, abs=1e-9)
    assert net.res_ext_grid.p_mw.sum() == pytest.approx(load_kw / 1000 + expected_loss_mw, abs=1e-9)
    result = solve_case(net)
    assert result["status"] == "ok"
    by_bus = {row["id"]: row["vm_pu"] for row in result["buses"]}
    assert by_bus["load"] == pytest.approx(vr / vs, abs=1e-8)
    assert result["lines"][0]["current_a"] == pytest.approx(current_a, abs=1e-5)
    assert result["power_balance"]["loss_kw"] == pytest.approx(expected_loss_mw * 1000, abs=1e-6)
