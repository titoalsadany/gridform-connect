"""Cross-solver reference (acceptance A1): the two-bus test grid that was exported to DIgSILENT PowerFactory 15.1.6 as
a DGS file, solved by GRIDFORM's engine (engine.solve_case: preflight, then pandapower's balanced AC load flow) and
compared with the values PowerFactory reported for the same grid.

The grid, as in the DGS file:
  ElmTerm Supply_400V 0.4 kV and Home_400V 0.4 kV
  TypLne  Test_Cable: uline 0.4 kV, sline 0.2 kA, rline 0.206 Ω/km, xline 0.08 Ω/km, cline 0
  ElmLne  0.1 km of Test_Cable from Supply_400V to Home_400V
  ElmXnet slack at Supply_400V, usetp 1.0 p.u.
  ElmLod  at Home_400V, plini 0.011 MW, qlini 0.002 Mvar

GRIDFORM has no builder for an arbitrary grid like this one (its networks are the allowlisted ones), so the grid is
built in plain pandapower and solved through the engine's own solve path.
"""
import pandapower as pp

from gridform.engine import solve_case

# PowerFactory 15.1.6, balanced AC load flow of the DGS grid above.
POWERFACTORY_HOME_VOLTAGE_PU = 0.99848
POWERFACTORY_CABLE_LOADING_PERCENT = 8.07


def dgs_grid():
    net = pp.create_empty_network(f_hz=50)
    supply = pp.create_bus(net, vn_kv=0.4, name="Supply_400V")
    home = pp.create_bus(net, vn_kv=0.4, name="Home_400V")
    pp.create_ext_grid(net, supply, vm_pu=1.0)
    pp.create_line_from_parameters(net, supply, home, length_km=0.1, r_ohm_per_km=0.206, x_ohm_per_km=0.08,
                                   c_nf_per_km=0, max_i_ka=0.2, name="Test_Cable")
    pp.create_load(net, home, p_mw=0.011, q_mvar=0.002, name="Load")
    return net


def test_two_bus_grid_matches_powerfactory():
    """Home bus voltage within 1e-5 p.u. of PowerFactory's 0.99848 p.u. (pandapower gives 0.9984814).

    Cable loading is defined as in both tools: the cable current divided by its rated current, in percent. The rated
    current is sline = max_i_ka = 0.2 kA, so loading = I / 200 A x 100. It must be within 0.05 percentage points of
    PowerFactory's 8.07 % (the current is about 16.16 A)."""
    result = solve_case(dgs_grid())
    assert result["status"] == "ok"
    voltage = {b["id"]: b["vm_pu"] for b in result["buses"]}
    assert voltage["Supply_400V"] == 1.0
    assert abs(voltage["Home_400V"] - POWERFACTORY_HOME_VOLTAGE_PU) <= 1e-5
    cable = next(line for line in result["lines"] if line["id"] == "Test_Cable")
    assert abs(cable["current_a"] / 200 * 100 - cable["loading_percent"]) < 1e-9
    assert abs(cable["loading_percent"] - POWERFACTORY_CABLE_LOADING_PERCENT) <= 0.05
