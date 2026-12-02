"""Structural acceptance is separate from the user's native import acceptance."""
from copy import deepcopy
import pytest
from gridform.powerfactory import export_snapshot, _Tables
from gridform import network
from test_powerfactory_export import parse, acceptance


def test_diagram_does_not_change_any_electrical_table():
    net = acceptance.fixture(solar=True, tap=-1)
    graphical = parse(export_snapshot(net)[0])
    electrical = parse(export_snapshot(net, include_diagram=False)[0])
    assert {k: v for k, v in graphical.items() if not k.startswith('IntGrf')} == electrical
    assert len(graphical['IntGrf']) == 8
    assert len(graphical['IntGrfcon']) == 7
    assert {r['sSymNam'] for r in graphical['IntGrf']} == {'ShortTermStrip', 'd_lin', 'd_tr2', 'd_load', 'd_net'}


def test_graphical_ports_follow_electrical_side_order_and_reference_real_objects():
    tables = parse(export_snapshot(acceptance.fixture())[0])
    ids = {r['ID'] for values in tables.values() for r in values}
    graphics = {r['ID']: r for r in tables['IntGrf']}
    for graphic in graphics.values():
        assert graphic['pDataObj'] in ids
    cubicles = {}
    for row in tables['StaCubic']:
        cubicles.setdefault(row['obj_id'], set()).add(int(row['obj_bus']))
    for gid, graphic in graphics.items():
        if graphic['sSymNam'] == 'ShortTermStrip':
            continue
        connections = [r for r in tables['IntGrfcon'] if r['fold_id'] == gid]
        assert {int(r['loc_name'].split('_')[1]) - 1 for r in connections} == cubicles[graphic['pDataObj']]
        for row in connections:
            count = int(row['rX:SIZEROW'])
            assert count == int(row['rY:SIZEROW'])
            points = [(float(row[f'rX:{i}']), float(row[f'rY:{i}'])) for i in range(count)]
            assert all(a[0] == b[0] or a[1] == b[1] for a, b in zip(points, points[1:]))


def test_parallel_circuits_have_distinct_ports_and_graphics():
    net = acceptance.fixture()
    net.line['parallel'] = 2
    t = parse(export_snapshot(net)[0])
    assert {'ln0_0', 'ln0_1'} <= {r['pDataObj'] for r in t['IntGrf']}
    ends = [r for r in t['IntGrfcon'] if r['fold_id'].startswith('gr_ln') and r['loc_name'] == 'GCO_1']
    assert ends[0]['rX:2'] != ends[1]['rX:2']


@pytest.mark.parametrize('network_id', list(network.SIMBENCH))
def test_every_exported_element_has_exactly_one_deterministic_graphic(network_id):
    net = network.build_network(network_id)
    text, manifest = export_snapshot(net)
    assert export_snapshot(deepcopy(net))[0] == text
    t = parse(text)
    assert {r['pDataObj'] for r in t['IntGrf']} == {r['dgs_id'] for r in manifest['mapping']}
    assert len(t['IntGrf']) == len(manifest['mapping'])
    assert len(t['IntGrfcon']) == len(t['StaCubic'])
    assert manifest['graphics']['external_acceptance'] == 'pending'


def test_dangling_graphical_reference_fails_before_serialization():
    tables = _Tables()
    tables.add('IntGrf', 'ID(a:40);pDataObj(p)', ['g', 'missing'])
    with pytest.raises(ValueError, match='Dangling'):
        tables.render()
