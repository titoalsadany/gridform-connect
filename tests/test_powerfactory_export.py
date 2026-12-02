"""Checks serialization and physical input preservation; not PowerFactory acceptance."""
from copy import deepcopy
import importlib.util
from pathlib import Path

import pandapower as pp
import pytest

from gridform.powerfactory import UnsupportedExport, export_snapshot, reference_results
from gridform import network

spec = importlib.util.spec_from_file_location('acceptance', Path(__file__).parents[1] / 'scripts/build_powerfactory_acceptance.py')
acceptance = importlib.util.module_from_spec(spec)
spec.loader.exec_module(acceptance)


def parse(text):
    tables = {}
    for line in text.splitlines():
        if line.startswith('$$'):
            table, *columns = line[2:].split(';')
            names = [c.split('(')[0] for c in columns]
            tables[table] = []
        elif line and not line.startswith('*'):
            values = line.split(';')
            assert len(values) == len(names)
            tables[table].append(dict(zip(names, values)))
    ids = [row['ID'] for rows in tables.values() for row in rows]
    assert len(set(ids)) == len(ids)
    for rows in tables.values():
        for row in rows:
            for field in ('fold_id', 'typ_id', 'obj_id'):
                if field in row:
                    assert not row[field] or row[field] in ids
    return tables


def test_transformer_units_connectivity_and_no_input_mutation():
    net = acceptance.fixture()
    before = pp.to_json(net)
    dgs, manifest = export_snapshot(net)
    t = parse(dgs)
    assert float(t['TypTr2'][0]['pcutr']) == pytest.approx(4.8)
    assert float(t['TypLne'][0]['cline']) == pytest.approx(.83)
    assert t['TypTr2'][0]['nt2ag'] == '5'
    assert t['TypTr2'][0]['tr2cn_h'] == 'D'
    assert len(t['StaCubic']) == 6
    assert pp.to_json(net) == before
    assert manifest['external_validation'] == 'pending'


def test_solar_pq_sign_and_scaled_load():
    net = acceptance.fixture(solar=True)
    net.load['scaling'] = .7
    net.sgen['q_mvar'] = -.005  # absorption: positive consumption in DGS
    t = parse(export_snapshot(net)[0])
    assert float(t['ElmLod'][0]['plini']) == pytest.approx(.0077)
    assert float(t['ElmLod'][1]['plini']) == pytest.approx(-.04)
    assert float(t['ElmLod'][1]['qlini']) == pytest.approx(.005)
    assert reference_results(net)['results']['ext_grid'][0]['p_mw'] < 0


def test_fixed_tap_changes_voltage_and_is_written():
    zero = acceptance.fixture()
    tapped = acceptance.fixture(tap=-1)
    t = parse(export_snapshot(tapped)[0])
    assert t['ElmTr2'][0]['nntap'] == '-1'
    assert t['ElmTr2'][0]['ntrcn'] == '0'
    assert reference_results(tapped)['results']['bus'][2]['vm_pu'] > reference_results(zero)['results']['bus'][2]['vm_pu']


def test_parallel_lines_are_explicit_circuits():
    net = acceptance.fixture()
    net.line['parallel'] = 2
    t = parse(export_snapshot(net)[0])
    assert len(t['ElmLne']) == 2
    assert len(t['StaCubic']) == 8
    assert {r['loc_name'] for r in t['ElmLne']} == {'Cable_100m_p1', 'Cable_100m_p2'}


@pytest.mark.parametrize('kind,field,value', [
    ('load', 'const_z_p_percent', 10), ('line', 'g_us_per_km', 1),
    ('trafo', 'tap_step_degree', 10), ('trafo', 'parallel', 2),
    ('trafo', 'tap_pos', 3), ('trafo', 'vector_group', 'unknown'),
    ('trafo', 'shift_degree', 0), ('line', 'df', 0),
    ('bus', 'name', 'bad;name'), ('load', 'scaling', float('nan')),
])
def test_unsupported_parameters_fail_closed(kind, field, value):
    net = acceptance.fixture()
    net[kind].loc[0, field] = value
    with pytest.raises((UnsupportedExport, ValueError)):
        export_snapshot(net)


def test_unsupported_device_not_silently_removed():
    net = acceptance.fixture()
    pp.create_storage(net, 2, p_mw=.01, max_e_mwh=.1)
    with pytest.raises(ValueError, match='storage'):
        export_snapshot(net)


@pytest.mark.parametrize('network_id', list(network.SIMBENCH))
def test_six_bundled_snapshots_export_complete_inventory(network_id):
    net = network.build_network(network_id)
    dgs, manifest = export_snapshot(net)
    t = parse(dgs)
    assert len(t['ElmTerm']) == len(net.bus)
    assert len(t['ElmLne']) == net.line.parallel.sum()
    assert len(t['ElmTr2']) == len(net.trafo)
    assert len(t['ElmLod']) == len(net.load) + len(net.sgen)
    assert len(t['StaCubic']) == 2 * len(net.line) + 2 * len(net.trafo) + len(net.load) + len(net.sgen) + 1
    assert reference_results(net)['summary']['status'] == 'ok'
