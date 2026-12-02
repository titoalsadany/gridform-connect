"""Deterministic schematic coordinates, independent of electrical parameters.

Coordinates feed the native DGS writer without changing electrical data.
Rendering and dense-network readability require external acceptance.
"""
from collections import deque


def hierarchical_layout(net):
    root = int(net.ext_grid.bus.iloc[0])
    neighbours = {int(i): set() for i in net.bus.index}
    for table, a, b in ((net.line, 'from_bus', 'to_bus'), (net.trafo, 'hv_bus', 'lv_bus')):
        for _, row in table.iterrows():
            x, y = int(row[a]), int(row[b])
            neighbours[x].add(y)
            neighbours[y].add(x)
    depth, parent, order = {root: 0}, {}, []
    pending = deque([root])
    while pending:
        node = pending.popleft()
        order.append(node)
        for child in sorted(neighbours[node]):
            if child not in depth:
                depth[child], parent[child] = depth[node] + 1, node
                pending.append(child)
    if len(order) != len(neighbours):
        raise ValueError('Cannot lay out disconnected buses')
    children = {i: [] for i in order}
    for child, ancestor in parent.items():
        children[ancestor].append(child)
    # Reserve room for every electrical attachment and branch port.
    degree = {i: 0 for i in order}
    for kind, a, b in (('line', 'from_bus', 'to_bus'), ('trafo', 'hv_bus', 'lv_bus')):
        for _, row in net[kind].iterrows():
            count = int(row.parallel) if kind == 'line' else 1
            degree[int(row[a])] += count
            degree[int(row[b])] += count
    for kind in ('load', 'sgen', 'ext_grid'):
        for bus in net[kind].bus:
            degree[int(bus)] += 1
    spans = {}
    for node in reversed(order):
        spans[node] = max(80.0, degree[node] * 8.75 + 40,
                          sum(spans[c] for c in children[node]))
    x, left = {}, {root: 0.0}
    for node in order:
        x[node] = left[node] + spans[node] / 2
        cursor = left[node]
        for child in children[node]:
            left[child] = cursor
            cursor += spans[child]
    buses = {str(i): {'x_mm': x[i], 'y_mm': depth[i] * 100.0,
                     'name': str(net.bus.at[i, 'name']), 'voltage_kv': float(net.bus.at[i, 'vn_kv'])}
             for i in order}
    routes = []
    for kind, a, b in (('line', 'from_bus', 'to_bus'), ('trafo', 'hv_bus', 'lv_bus')):
        for index, row in net[kind].iterrows():
            start, end = buses[str(int(row[a]))], buses[str(int(row[b]))]
            middle = (start['y_mm'] + end['y_mm']) / 2
            points = [[start['x_mm'], start['y_mm']], [start['x_mm'], middle],
                      [end['x_mm'], middle], [end['x_mm'], end['y_mm']]]
            routes.append({'kind': kind, 'index': int(index), 'points_mm': points})
    return {'units': 'mm', 'layout': 'hierarchical', 'buses': buses, 'routes': routes,
            'native_graphics_verified': False}
