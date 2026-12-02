"""Experimental DGS 5 snapshot export. External acceptance is recorded separately.

Only balanced, fixed-PQ, 50 Hz snapshots are supported. PV is represented by
negative PQ load, not an inverter controller. Unsupported data fails closed.
"""
from collections import OrderedDict
from copy import deepcopy
import hashlib
import math
import re

import pandas as pd

from . import engine


class UnsupportedExport(ValueError):
    """The snapshot cannot be represented without an unapproved approximation."""


def _number(value):
    number = float(value)
    if not math.isfinite(number):
        raise UnsupportedExport('Non-finite export parameter')
    return format(number, '.15g')


def _name(value):
    text = str(value)
    if not text or len(text) > 40 or not text.isascii() or any(c in text for c in ';\r\n"'):
        raise UnsupportedExport('DGS names must be ASCII, 1–40 characters, without delimiters')
    return text


def _zero(table, columns):
    for column in columns:
        if column in table and (table[column].fillna(0).astype(float).abs() > 1e-12).any():
            raise UnsupportedExport('Unsupported nonzero parameter: ' + column)


def _vector(row):
    group = row.get('vector_group')
    if not isinstance(group, str) or not group:
        match = re.search(r'\b(Dyn(?:5|11)|Yyn0|YNyn0|Yy0)\b', str(row.get('source_type', '')))
        group = match.group(1) if match else ''
    choices = {'Dyn5': ('D', 'YN', 5), 'Dyn11': ('D', 'YN', 11),
               'Yyn0': ('Y', 'YN', 0), 'YNyn0': ('YN', 'YN', 0), 'Yy0': ('Y', 'Y', 0)}
    if group not in choices:
        raise UnsupportedExport('Transformer needs an explicit supported vector group')
    hv, lv, clock = choices[group]
    if not math.isclose((float(row.shift_degree) - clock * 30) % 360, 0, abs_tol=1e-9):
        raise UnsupportedExport('Transformer vector group and phase shift disagree')
    return hv, lv, clock


def _validate(net):
    engine.preflight(net)
    supported = {'bus', 'line', 'trafo', 'load', 'sgen', 'ext_grid'}
    for key, value in net.items():
        if isinstance(value, pd.DataFrame) and not value.empty and not key.startswith(('res_', '_')):
            if key not in supported and key not in ('bus_geodata', 'line_geodata'):
                raise UnsupportedExport('Unsupported nonempty table: ' + key)
    if float(net.f_hz) != 50:
        raise UnsupportedExport('This compatibility target requires 50 Hz')
    for key in supported:
        for name in net[key].name:
            _name(name)
        if net[key].name.duplicated().any():
            raise UnsupportedExport('Duplicate element names in ' + key)
    _zero(net.load, ['const_z_percent', 'const_i_percent', 'const_z_p_percent',
                     'const_i_p_percent', 'const_z_q_percent', 'const_i_q_percent'])
    _zero(net.line, ['g_us_per_km'])
    _zero(net.trafo, ['tap_step_degree', 'tap2_step_percent'])
    for key in ('line', 'trafo'):
        for _, row in net[key].iterrows():
            if float(row.parallel) < 1 or float(row.parallel) != int(row.parallel):
                raise UnsupportedExport('Invalid parallel circuit count')
            if not 0 < float(row.df) <= 1:
                raise UnsupportedExport('Invalid derating factor')
    for _, row in net.line.iterrows():
        if net.bus.at[row.from_bus, 'vn_kv'] != net.bus.at[row.to_bus, 'vn_kv']:
            raise UnsupportedExport('Line connects different voltage levels')
    for _, row in net.trafo.iterrows():
        _vector(row)
        if row.parallel != 1 or row.df != 1:
            raise UnsupportedExport('Parallel/derated transformers require a separate mapping')
        if row.get('tap_dependency_table', False):
            raise UnsupportedExport('Tap-dependent transformer tables are unsupported')
        if row.get('tap_changer_type') not in ('Ratio', None):
            raise UnsupportedExport('Only fixed ratio taps are supported')
        if row.get('tap_changer_type') == 'Ratio':
            if row.tap_side not in ('hv', 'lv'):
                raise UnsupportedExport('Invalid transformer tap side')
            for field in ('tap_pos', 'tap_neutral', 'tap_min', 'tap_max'):
                if not math.isfinite(float(row[field])) or row[field] != int(row[field]):
                    raise UnsupportedExport('Noninteger or undefined tap position')
            if not row.tap_min <= row.tap_pos <= row.tap_max:
                raise UnsupportedExport('Tap position outside range')


class _Tables:
    def __init__(self):
        self.tables = OrderedDict()
        self.cubicles = []
        self.mapping = []

    def add(self, table, columns, values):
        header, rows = self.tables.setdefault(table, (columns, []))
        if header != columns:
            raise ValueError('Inconsistent DGS schema')
        rows.append(values)

    def connect(self, element_id, buses):
        for side, bus in enumerate(buses):
            cid = 'c' + str(len(self.cubicles))
            self.cubicles.append([cid, cid, 'b' + str(bus), side, element_id])

    def record(self, table, index, name, export_id, export_name):
        self.mapping.append(dict(table=table, index=int(index), name=name,
                                 dgs_id=export_id, dgs_name=export_name))

    def validate(self):
        ids = [row[0] for _, rows in self.tables.values() for row in rows]
        if len(set(ids)) != len(ids):
            raise ValueError('Duplicate DGS identifier')
        for columns, rows in self.tables.values():
            fields = columns.split(';')
            for row in rows:
                if len(row) != len(fields):
                    raise ValueError('DGS row does not match schema')
                for field, value in zip(fields, row):
                    if field.endswith('(p)') and value and value not in ids:
                        raise ValueError('Dangling DGS reference: ' + str(value))

    def render(self):
        for row in self.cubicles:
            self.add('StaCubic', 'ID(a:40);loc_name(a:40);fold_id(p);obj_bus(i);obj_id(p)', row)
        self.validate()
        output = ['* GRIDFORM experimental balanced snapshot; external acceptance pending']
        for table, (columns, rows) in self.tables.items():
            output.append('$$' + table + ';' + columns)
            for row in rows:
                output.append(';'.join(_number(v) if isinstance(v, (int, float)) else str(v) for v in row))
        return '\r\n'.join(output) + '\r\n'


def _lines(net, tables):
    for index, row in net.line.iterrows():
        tid = 'lt' + str(index)
        tables.add('TypLne', 'ID(a:40);loc_name(a:40);uline(r);sline(r);rline(r);xline(r);cline(r);nlnph(i);nneutral(i)',
                   [tid, tid, net.bus.at[row.from_bus, 'vn_kv'], row.max_i_ka,
                    row.r_ohm_per_km, row.x_ohm_per_km, row.c_nf_per_km / 1000, 3, 0])
        for circuit in range(int(row.parallel)):
            eid = 'ln' + str(index) + '_' + str(circuit)
            name = _name(row['name'] if row.parallel == 1 else row['name'] + '_p' + str(circuit + 1))
            tables.add('ElmLne', 'ID(a:40);loc_name(a:40);fold_id(p);typ_id(p);dline(r);fline(r)',
                       [eid, name, 'net', tid, row.length_km, row.df])
            tables.connect(eid, [row.from_bus, row.to_bus])
            tables.record('line', index, row['name'], eid, name)


def _transformers(net, tables):
    for index, row in net.trafo.iterrows():
        hv, lv, clock = _vector(row)
        tap = row.get('tap_changer_type') == 'Ratio'
        tid, eid = 'tt' + str(index), 'tr' + str(index)
        tables.add('TypTr2', 'ID(a:40);loc_name(a:40);strn(r);utrn_h(r);utrn_l(r);uktr(r);pcutr(r);pfe(r);curmg(r);frnom(r);tr2cn_h(a:2);tr2cn_l(a:2);nt2ag(i);tap_side(i);dutap(r);phitr(r);nntap0(i);ntpmn(i);ntpmx(i)',
                   [tid, tid, row.sn_mva, row.vn_hv_kv, row.vn_lv_kv, row.vk_percent,
                    row.vkr_percent * row.sn_mva * 10, row.pfe_kw, row.i0_percent, 50,
                    hv, lv, clock, 0 if row.get('tap_side') == 'hv' else 1,
                    row.tap_step_percent if tap else 0, 0, int(row.tap_neutral) if tap else 0,
                    int(row.tap_min) if tap else 0, int(row.tap_max) if tap else 0])
        tables.add('ElmTr2', 'ID(a:40);loc_name(a:40);fold_id(p);typ_id(p);nntap(i);ntrcn(i)',
                   [eid, row['name'], 'net', tid, int(row.tap_pos) if tap else 0, 0])
        tables.connect(eid, [row.hv_bus, row.lv_bus])
        tables.record('trafo', index, row['name'], eid, row['name'])


def export_snapshot(net, name='GRIDFORM_Phase4_Test', *, include_diagram=True):
    """Return DGS text and manifest without modifying the input network.

    Native graphics are optional. No result, controller, annual profile or protection model is exported.
    Caller must resolve a specific operating point before invoking this function.
    """
    _validate(net)
    tables = _Tables()
    tables.add('General', 'ID(a:40);Descr(a:40);Val(a:40)', ['g1', 'Version', '5.0'])
    tables.add('General', 'ID(a:40);Descr(a:40);Val(a:40)', ['g2', 'Source', 'GFM'])
    tables.add('ElmNet', 'ID(a:40);loc_name(a:40)', ['net', _name(name)])
    for index, row in net.bus.iterrows():
        eid = 'b' + str(index)
        tables.add('ElmTerm', 'ID(a:40);loc_name(a:40);fold_id(p);iUsage(i);uknom(r)',
                   [eid, row['name'], 'net', 0, row.vn_kv])
        tables.record('bus', index, row['name'], eid, row['name'])
    _lines(net, tables)
    _transformers(net, tables)
    for index, row in net.ext_grid.iterrows():
        eid = 'src' + str(index)
        tables.add('ElmXnet', 'ID(a:40);loc_name(a:40);fold_id(p);bustp(a:2);usetp(r);phiini(r)',
                   [eid, row['name'], 'net', 'SL', row.vm_pu, row.va_degree])
        tables.connect(eid, [row.bus])
        tables.record('ext_grid', index, row['name'], eid, row['name'])
    for kind, sign in (('load', 1), ('sgen', -1)):
        for index, row in net[kind].iterrows():
            eid = kind + str(index)
            name = _name(('PV_' if kind == 'sgen' else '') + row['name'])
            tables.add('ElmLod', 'ID(a:40);loc_name(a:40);fold_id(p);plini(r);qlini(r);scale0(r)',
                       [eid, name, 'net', sign * row.p_mw * row.scaling,
                        sign * row.q_mvar * row.scaling, 1])
            tables.connect(eid, [row.bus])
            tables.record(kind, index, row['name'], eid, name)
    graphics = {"included": False}
    if include_diagram:
        from .powerfactory_graphics import add_native_graphics
        graphics = add_native_graphics(net, tables)
    text = tables.render()
    return text, {'format': 'DGS 5.0', 'target': 'PowerFactory',
                  'external_validation': 'pending', 'graphics': graphics, 'sha256': hashlib.sha256(text.encode('ascii')).hexdigest(),
                  'mapping': tables.mapping, 'counts': {k: len(v[1]) for k, v in tables.tables.items()},
                  'scope': ['50 Hz balanced AC fixed-PQ snapshot',
                            'Static generation represented as negative PQ load, no inverter controls',
                            'Fixed transformer tap; automatic control disabled',
                            'Parallel lines expanded into individual identical circuits',
                            'Native diagram import acceptance pending; no protection, zero-sequence or time-series export']}


def reference_results(net):
    """Numerical reference from GRIDFORM's production solver, not a PF result."""
    solved = deepcopy(net)
    result = engine.solve_case(solved, copy=False)
    if result['status'] != 'ok':
        raise ValueError('Reference calculation failed: ' + result.get('error', 'unknown'))
    tables = {}
    fields = {'bus': ['vm_pu', 'va_degree'], 'line': ['loading_percent', 'i_from_ka', 'i_to_ka', 'pl_mw'],
              'trafo': ['loading_percent', 'i_hv_ka', 'i_lv_ka', 'pl_mw'],
              'ext_grid': ['p_mw', 'q_mvar']}
    for kind, columns in fields.items():
        tables[kind] = [{'name': str(solved[kind].at[i, 'name']),
                         **{column: float(row[column]) for column in columns}}
                        for i, row in solved['res_' + kind].iterrows()]
    return {'solver': 'pandapower', 'solver_settings': engine.solver_settings(net),
            'results': tables, 'summary': result}
