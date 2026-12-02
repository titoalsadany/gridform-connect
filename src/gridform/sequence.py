"""Zero-sequence and source data that unbalanced load flow and short-circuit calculation need.

SimBench gives positive-sequence data only. Everything added here is a stated planning
assumption, returned in ASSUMPTIONS so the interface can show it next to every result.
"""

ASSUMPTIONS = {
    "line_zero_sequence": "Zero-sequence cable impedance = 4 x positive sequence (four-core cable, return through a neutral of equal cross-section: Z0 = Z1 + 3 ZN). Zero-sequence capacitance = positive sequence.",
    "transformer": "Vector group Dyn5; zero-sequence short-circuit voltage equal to the positive-sequence value.",
    "upstream_grid": "20 kV source fault level: 250 MVA maximum, 100 MVA minimum, R/X = 0.1, X0/X = 1.",
    "cable_end_temperature": "Conductor end temperature for minimum fault current: 160 °C.",
    "zero_sequence_details": "Transformer zero-sequence magnetising impedance 100 % and purely reactive; 90 % of the transformer's zero-sequence impedance on the 20 kV side; 20 kV source zero-sequence R0/X0 = 0.1.",
}
SOURCE = {"s_sc_max_mva": 250.0, "s_sc_min_mva": 100.0, "rx_max": 0.1, "rx_min": 0.1,
          "x0x_max": 1.0, "x0x_min": 1.0, "r0x0_max": 0.1, "r0x0_min": 0.1}
LINE_Z0_FACTOR = 4.0


def add_sequence_data(net, source=None):
    """Fill the columns pandapower's runpp_3ph and calc_sc require. Changes net in place and returns it."""
    net.line["r0_ohm_per_km"] = net.line.r_ohm_per_km * LINE_Z0_FACTOR
    net.line["x0_ohm_per_km"] = net.line.x_ohm_per_km * LINE_Z0_FACTOR
    net.line["c0_nf_per_km"] = net.line.c_nf_per_km
    net.line["endtemp_degree"] = 160.0
    net.trafo["vector_group"] = "Dyn"
    net.trafo["vk0_percent"] = net.trafo.vk_percent
    net.trafo["vkr0_percent"] = net.trafo.vkr_percent
    net.trafo["mag0_percent"] = 100.0
    net.trafo["mag0_rx"] = 0.0
    net.trafo["si0_hv_partial"] = 0.9
    for key, value in {**SOURCE, **(source or {})}.items():
        net.ext_grid[key] = value
    return net
