"""Hand check: one two-bus 400 V circuit, solved by pandapower and by the textbook formulas side by side."""
import math

import pandapower as pp
from pandapower.powerflow import LoadflowNotConverged

LIMITS = {'p_kw': (0.1, 250), 'length_m': (1, 2000), 'r_ohm_per_km': (0.01, 5), 'x_ohm_per_km': (0, 2), 'cos_phi': (0.8, 1)}

FORMULAS = {
    'current': 'I = P / (√3 · U · cos φ)',
    'drop': 'ΔU ≈ √3 · I · (R · cos φ + X · sin φ)',
    'drop_percent': 'ΔU % = ΔU / U · 100',
}

EXPLANATION = (
    'The hand formula takes the current from the sending voltage and does not account for the current rising as the '
    'receiving voltage drops, so the solver, which solves the constant-power load exactly, finds a slightly larger drop. '
    'The gap grows with load and cable length.'
)

ASSUMPTIONS = [
    'Balanced three-phase circuit, solved as a single-phase equivalent.',
    'No shunt (capacitance) in the cable.',
    'The load is constant power (it draws more current as the voltage falls).',
    'Default resistance 0.206 Ω/km is an example value of the size of a 4×150 mm² aluminium cable (NAYY 4×150-like), not a claim about a specific product.',
    'Voltage drop is the difference between the sending and receiving line-to-line voltage.',
]


NO_SUPPLY = 'This load cannot be supplied over this cable: the power flow does not converge.'
COLLAPSE_PU = 0.5


class Unsupplyable(ValueError):
    """The load cannot be carried by this circuit; the message is shown to the user as is."""


def _rel(diff, ref):
    return diff / ref * 100 if ref else 0.0


def circuit(p_kw=11.0, length_m=100, r_ohm_per_km=0.206, x_ohm_per_km=0.08, cos_phi=1.0, u_kv=0.4):
    u_v = u_kv * 1000
    length_km = length_m / 1000
    r_ohm, x_ohm = r_ohm_per_km * length_km, x_ohm_per_km * length_km
    sin_phi = math.sqrt(max(0.0, 1 - cos_phi ** 2))

    i_hand = p_kw * 1000 / (math.sqrt(3) * u_v * cos_phi)
    drop_hand = math.sqrt(3) * i_hand * (r_ohm * cos_phi + x_ohm * sin_phi)

    if drop_hand >= u_v * COLLAPSE_PU:
        raise Unsupplyable(NO_SUPPLY)

    net = pp.create_empty_network(f_hz=50)
    source = pp.create_bus(net, vn_kv=u_kv, name='source')
    load = pp.create_bus(net, vn_kv=u_kv, name='load')
    pp.create_ext_grid(net, source, vm_pu=1.0)
    pp.create_line_from_parameters(net, source, load, length_km=length_km, r_ohm_per_km=r_ohm_per_km,
                                   x_ohm_per_km=x_ohm_per_km, c_nf_per_km=0, max_i_ka=1)
    pp.create_load(net, load, p_mw=p_kw / 1000, q_mvar=p_kw / 1000 * sin_phi / cos_phi)
    try:
        pp.runpp(net, algorithm='nr', init='flat', tolerance_mva=1e-10, numba=False)
    except LoadflowNotConverged as exc:
        raise Unsupplyable(NO_SUPPLY) from exc
    vm = float(net.res_bus.loc[load, 'vm_pu'])
    if not math.isfinite(vm) or vm < COLLAPSE_PU:
        raise Unsupplyable(NO_SUPPLY)
    i_solver = float(net.res_line.loc[0, 'i_ka']) * 1000
    drop_solver = u_v * (1 - vm)

    return {
        'inputs': {'p_kw': p_kw, 'length_m': length_m, 'r_ohm_per_km': r_ohm_per_km, 'x_ohm_per_km': x_ohm_per_km,
                   'cos_phi': cos_phi, 'u_kv': u_kv, 'r_ohm': r_ohm, 'x_ohm': x_ohm},
        'hand': {'current_a': i_hand, 'drop_v': drop_hand, 'drop_percent': drop_hand / u_v * 100, 'formulas': FORMULAS},
        'solver': {'current_a': i_solver, 'receiving_voltage_v': u_v * vm, 'receiving_voltage_pu': vm,
                   'drop_v': drop_solver, 'drop_percent': (1 - vm) * 100,
                   'losses_w': float(net.res_line.loc[0, 'pl_mw']) * 1e6},
        'difference': {
            'current_a': i_solver - i_hand, 'current_percent': _rel(i_solver - i_hand, i_hand),
            'drop_v': drop_solver - drop_hand, 'drop_percent_of_hand': _rel(drop_solver - drop_hand, drop_hand),
            'explanation': EXPLANATION},
        'assumptions': ASSUMPTIONS,
    }
