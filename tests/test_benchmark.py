import pytest
import pandas as pd
from pandapower.networks import simple_four_bus_system
from gridform.network import build_network, network_detail, network_catalog, model_fingerprint
from gridform.models import StudyInput
from gridform.engine import assess, solve_case


def test_public_example_preserves_electrical_parameters():
    upstream = simple_four_bus_system()
    supported = build_network('four_bus_example_v1')
    for table in ('line', 'trafo', 'load', 'sgen', 'ext_grid'):
        pd.testing.assert_frame_equal(upstream[table], supported[table])
    pd.testing.assert_frame_equal(upstream.bus.drop(columns='name'), supported.bus.drop(columns='name'))
    assert solve_case(supported)['status'] == 'ok'


def test_registry_and_topology_consistency():
    assert len(network_catalog()) == 8          # five-house, four-bus, rural village and urban district today, 2024 and 2034
    for entry in network_catalog():
        ids = {b['id'] for b in entry['buses']}
        assert len(ids) == entry['bus_count']
        assert set(entry['connection_buses']) <= ids
        for edge in entry['edges']:
            assert edge['from'] in ids and edge['to'] in ids
        assert entry == network_detail(entry['id'])


def test_model_fingerprint_detects_parameter_change():
    net = build_network('four_bus_example_v1')
    before = model_fingerprint(net)
    net.line.loc[0, 'length_km'] += .001
    assert model_fingerprint(net) != before


def test_reject_cross_network_connection():
    with pytest.raises(ValueError, match='selected network'):
        assess(StudyInput(network_id='four_bus_example_v1'))


def test_public_example_assessment_is_reproducible():
    study = StudyInput(network_id='four_bus_example_v1', request={'bus_id':'benchmark_3', 'kind':'pv','p_kw':5}, uncertainty={'samples':2})
    result = assess(study)
    assert result['status'] == 'ok'
    assert result == assess(study)
    assert result['provenance']['network']['id'] == study.network_id
    assert len(result['cases']) == 4
    for case in result['cases']:
        for phase in ('baseline','proposed'):
            assert abs(case[phase]['power_balance']['residual_kw']) < 1e-5


def test_numeric_solver_error_is_inconclusive(monkeypatch):
    import gridform.engine as engine
    def fail(*args, **kwargs):
        raise FloatingPointError("injected numerical failure")
    monkeypatch.setattr(engine.pp, "runpp", fail)
    result = assess(StudyInput())
    assert result["status"] == "error"
    assert result["summary"]["robustness"] == "indeterminate"
    assert all(case["proposed"]["within_limits"] is None for case in result["cases"])
