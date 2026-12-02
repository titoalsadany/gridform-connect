"""Native DGS graphics using observed reference fields; import acceptance pending.

IEEE_14.dgs establishes the DGS 5 bus/line/transformer/load schemas. The
external-grid symbol d_net is observed in VeraGrid's external-grid DGS fixture.
No upstream implementation or vendor graphical asset is embedded here.
"""
from collections import defaultdict
import math

from .powerfactory_layout import hierarchical_layout

GRAPH_COLUMNS = ('ID(a:40);loc_name(a:40);fold_id(p);iCol(i);iVis(i);iLevel(i);'
                 'rCenterX(r);rCenterY(r);sSymNam(a:40);pDataObj(p);iRot(i);rSizeX(r);rSizeY(r)')
CONNECTION_COLUMNS = ('ID(a:40);loc_name(a:40);fold_id(p);rX:SIZEROW(i);'
                      'rX:0(r);rX:1(r);rX:2(r);rX:3(r);rY:SIZEROW(i);'
                      'rY:0(r);rY:1(r);rY:2(r);rY:3(r)')


def _connection(tables, graphic, side, points):
    if not 2 <= len(points) <= 4 or any(not math.isfinite(v) for p in points for v in p):
        raise ValueError('Invalid graphical connection coordinates')
    xs, ys = ([p[axis] for p in points] for axis in (0, 1))
    tables.add('IntGrfcon', CONNECTION_COLUMNS,
               [f'{graphic}_c{side}', f'GCO_{side + 1}', graphic,
                len(points), *xs, *([''] * (4 - len(xs))),
                len(points), *ys, *([''] * (4 - len(ys)))])


def add_native_graphics(net, tables):
    layout = hierarchical_layout(net)
    tables.add('IntGrfnet', 'ID(a:40);loc_name(a:40);fold_id(p);snap_on(i);grid_on(i);ortho_on(i)',
               ['diagram', 'GRIDFORM single-line diagram', '', 1, 1, 2])
    ports = defaultdict(list)
    for _, _, bus, side, eid in tables.cubicles:
        ports[bus].append((eid, side))
    anchors = {}
    for index in net.bus.index:
        bus = 'b' + str(index)
        position = layout['buses'][str(index)]
        x, y = position['x_mm'] + 50, position['y_mm'] + 50
        width = max(17.5, (len(ports[bus]) - 1) * 8.75)
        tables.add('IntGrf', GRAPH_COLUMNS,
                   ['gr_' + bus, 'gr_' + bus, 'diagram', 1, 1, 1,
                    x, y, 'ShortTermStrip', bus, 0, width / 8.75, 1])
        for slot, port in enumerate(sorted(ports[bus])):
            anchors[port] = [x + (slot - (len(ports[bus]) - 1) / 2) * 8.75, y]
    by_element = defaultdict(dict)
    for _, _, bus, side, eid in tables.cubicles:
        by_element[eid][side] = anchors[eid, side]
    lanes = defaultdict(list)
    for record in tables.mapping:
        if record['table'] in ('line', 'trafo'):
            eid = record['dgs_id']
            a, b = by_element[eid][0], by_element[eid][1]
            lanes[tuple(sorted((a[1], b[1])))].append(eid)
    lane_offsets = {eid: (slot / (len(group) - 1) - .5) * 30 if len(group) > 1 else 0
                    for group in lanes.values() for slot, eid in enumerate(group)}
    for record in tables.mapping:
        kind, eid = record['table'], record['dgs_id']
        if kind == 'bus':
            continue
        endpoints = by_element[eid]
        graphic = 'gr_' + eid
        if kind in ('line', 'trafo'):
            a, b = endpoints[0], endpoints[1]
            x, y = a[0], (a[1] + b[1]) / 2 + lane_offsets[eid]
            symbol, rotation = ('d_lin', 0) if kind == 'line' else ('d_tr2', 0)
            offset = 4.375 if kind == 'trafo' else 0
            _connection(tables, graphic, 0, [[x, y - offset], [a[0], y - offset], a])
            _connection(tables, graphic, 1, [[x, y + offset], [b[0], y + offset], b])
        else:
            a = endpoints[0]
            source = kind == 'ext_grid'
            x, y = a[0], a[1] + (-25 if source else 25)
            symbol, rotation = ('d_net', 0) if source else ('d_load', 180)
            _connection(tables, graphic, 0, [[x, y + (4.375 if source else -4.375)], a])
        tables.add('IntGrf', GRAPH_COLUMNS,
                   [graphic, graphic, 'diagram', 1, 1, 1, x, y, symbol, eid, rotation, 1, 1])
    return {'included': True, 'layout': 'hierarchical', 'units': 'mm',
            'external_acceptance': 'pending', 'source_symbol_cross_target_acceptance': 'pending',
            'labels': 'PowerFactory native object labels; formatting uses installation defaults',
            'generation_symbol': 'd_load because generation is exported as negative PQ ElmLod'}
