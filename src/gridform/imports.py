"""Import a low-voltage network from a file and check its data before anything is calculated.

Accepted: pandapower JSON and pandapower Excel. Most other tools reach these formats through
pandapower's converters (CIM/CGMES, MATPOWER, UCTE, PowerFactory with its Python API).

The import never runs code from the file: a JSON file may only contain the two object types
a plain network uses, and an Excel file is read as tables. Every change made to the data is
listed in the report, so the "Grid data" view can show exactly what was imported and how.
"""
import io
import json
import math
from collections import deque
from hashlib import sha256

import numpy as np
import pandapower as pp

from . import engine
from .network import register_upload

MAX_BYTES = 5_000_000
MAX_BUSES = 600
MAX_HOMES = 200
ALLOWED_OBJECTS = {("pandapower.auxiliary", "pandapowerNet"), ("pandas.core.frame", "DataFrame")}
UNSUPPORTED = ("trafo3w", "gen", "storage", "shunt", "impedance", "dcline", "ward", "xward", "svc", "tcsc", "ssc")


class ImportRejected(ValueError):
    """The file cannot be used; `report` says why."""
    def __init__(self, report):
        super().__init__(next((r["found"] for r in report if r["level"] == "block"), "The file cannot be used."))
        self.report = report


def _row(report, check, found, action, level="info"):
    report.append({"check": check, "found": found, "action": action, "level": level})


def _read(data: bytes, filename: str, report):
    if len(data) > MAX_BYTES:
        _row(report, "File size", f"{len(data) / 1e6:.1f} MB", "Files up to 5 MB are accepted.", "block")
        raise ImportRejected(report)
    name = (filename or "").lower()
    if name.endswith(".json"):
        try:
            doc = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            _row(report, "File format", "Not valid JSON", "Export the network again with pandapower.to_json.", "block")
            raise ImportRejected(report)
        objects, embedded = set(), False

        def walk(node):
            nonlocal embedded
            if isinstance(node, dict):
                if "_module" in node or "_class" in node:
                    objects.add((node.get("_module"), node.get("_class")))
                    if isinstance(node.get("_object"), str) and '"_module"' in node["_object"]:
                        embedded = True
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for value in node:
                    walk(value)
        walk(doc)
        foreign = objects - ALLOWED_OBJECTS
        if ("pandapower.auxiliary", "pandapowerNet") not in objects:
            _row(report, "File content", "This is not a pandapower network file",
                 "Export the network from pandapower with pandapower.to_json, or use the Excel export (to_excel).", "block")
            raise ImportRejected(report)
        if foreign or embedded:
            _row(report, "File content", "The file contains objects other than network tables (for example controllers)",
                 "Only plain network data is accepted. Remove controllers and other objects, then export again.", "block")
            raise ImportRejected(report)
        net = pp.from_json_string(data.decode("utf-8"))
        _row(report, "File format", "pandapower JSON", "Read as network tables only.")
        return net
    if name.endswith(".xlsx"):
        try:   # what pandapower.from_excel does, without needing a file on disk
            import pandas as pd
            from pandapower.io_utils import from_dict_of_dfs
            from pandapower.convert_format import convert_format
            sheets = pd.read_excel(io.BytesIO(data), sheet_name=None, index_col=0, engine="openpyxl")
            net = from_dict_of_dfs(sheets)
            convert_format(net)
        except Exception:
            _row(report, "File format", "Not a pandapower Excel workbook", "Export the network with pandapower.to_excel.", "block")
            raise ImportRejected(report)
        _row(report, "File format", "pandapower Excel workbook", "Read as network tables only.")
        return net
    _row(report, "File format", f"'{filename}' is neither .json nor .xlsx",
         "Upload a pandapower JSON or Excel file. Other formats can be converted with pandapower first.", "block")
    raise ImportRejected(report)


def _clean(net, report):
    """Bring the network into the shape the engine supports, recording each change."""
    for table in UNSUPPORTED:
        if table in net and len(net[table]):
            _row(report, "Equipment types", f"{len(net[table])} element(s) of type '{table}'",
                 "Not supported by this tool, which models one transformer feeding a low-voltage grid.", "block")
    if "controller" in net and len(net.controller):
        _row(report, "Controllers", f"{len(net.controller)} controller(s)", "Not supported; remove them before export.", "block")
    if len(net.ext_grid) != 1:
        _row(report, "Supply point", f"{len(net.ext_grid)} external grids", "Exactly one is needed: the medium-voltage supply.", "block")
    if len(net.trafo) != 1:
        _row(report, "Substation", f"{len(net.trafo)} transformers", "Exactly one transformer is needed: one substation feeding one LV grid.", "block")
    if any(r["level"] == "block" for r in report):
        raise ImportRejected(report)

    sw = net.switch
    if len(sw):
        coupled = sw[(sw.et == "b") & sw.closed.astype(bool)]
        if "z_ohm" in coupled and (coupled.z_ohm.fillna(0) != 0).any():
            _row(report, "Switches", "Closed bus coupling has nonzero impedance",
                 "A nonideal bus coupling cannot be merged without changing the circuit.", "block")
            raise ImportRejected(report)
        open_lines = sorted(set(sw[(sw.et == "l") & ~sw.closed.astype(bool)].element.astype(int)))
        if ((sw.et == "t") & ~sw.closed.astype(bool)).any():
            _row(report, "Switches", "The transformer is switched off", "Close the transformer switch before export.", "block")
            raise ImportRejected(report)
        groups = {}
        def root(b):
            while groups.get(b, b) != b:
                b = groups[b]
            return b
        for _, s in sw[(sw.et == "b") & sw.closed.astype(bool)].iterrows():
            a, b = root(int(s.bus)), root(int(s.element))
            if a != b:
                groups[max(a, b)] = min(a, b)
        fused = 0
        members = {}
        for b in list(groups):
            members.setdefault(root(b), []).append(b)
        for keep, others in members.items():
            pp.toolbox.fuse_buses(net, keep, others)
            fused += len(others)
        if open_lines:
            pp.toolbox.drop_lines(net, open_lines)
        net.switch = net.switch.iloc[0:0]
        _row(report, "Switches", f"{len(sw)} switches: {len(open_lines)} open line switch(es), {fused} bus coupling(s) closed",
             "Open lines removed, closed bus couplings merged into one bus, other closed switches ignored.", "warn" if open_lines else "info")

    for table in ("line", "load", "sgen"):
        off = net[table].index[~net[table].in_service.astype(bool)]
        if len(off):
            pp.toolbox.drop_elements(net, table, off)
            _row(report, "Out-of-service equipment", f"{len(off)} {table}(s) marked out of service", "Removed: they do not take part in the calculation.", "warn")

    # Everything must be supplied from the one transformer, and the LV side must be radial.
    trafo = net.trafo.iloc[0]
    if float(net.bus.at[int(trafo.lv_bus), "vn_kv"]) > 1.0:
        _row(report, "Voltage level", f"Transformer low-voltage side at {float(net.bus.at[int(trafo.lv_bus), 'vn_kv'])} kV",
             "This tool checks low-voltage grids (up to 1 kV).", "block")
        raise ImportRejected(report)
    links = {}
    for i, row in net.line.iterrows():
        links.setdefault(int(row.from_bus), []).append(int(row.to_bus))
        links.setdefault(int(row.to_bus), []).append(int(row.from_bus))
    lv, mv = int(trafo.lv_bus), int(trafo.hv_bus)
    seen, queue = {lv}, deque([lv])
    while queue:
        for nxt in links.get(queue.popleft(), []):
            if nxt not in seen:
                seen.add(nxt); queue.append(nxt)
    stray = set(net.bus.index) - seen - {mv}
    if stray:
        stray_loads = int(net.load.bus.isin(stray).sum())
        pp.toolbox.drop_buses(net, list(stray))
        _row(report, "Unsupplied parts", f"{len(stray)} bus(es) not connected to the transformer ({stray_loads} with consumers)",
             "Removed. Check whether a switch in the source data should be closed.", "warn")
    lv_lines = int(len(net.line))
    if lv_lines != len(seen) - 1:
        _row(report, "Grid structure", f"{lv_lines} cables between {len(seen)} buses: the grid contains a ring or mesh",
             "Low-voltage grids are run radially. Open one switch per ring in the source data and export again.", "block")
        raise ImportRejected(report)
    if int(net.ext_grid.bus.iloc[0]) != mv:
        _row(report, "Supply point", "The external grid is not at the transformer's high-voltage side",
             "Connect the external grid to the transformer's high-voltage bus.", "block")
        raise ImportRejected(report)
    if len(net.load) == 0:
        _row(report, "Consumers", "No loads in the file", "A connection point is a bus with a consumer. Add the household loads.", "block")
        raise ImportRejected(report)
    return lv, mv


def source_label(table, index):
    label = table.at[index, "name"] if "name" in table else None
    return {"id": str(index), "name": str(label) if isinstance(label, str) else None}


def _rebuild(src, lv, mv, report):
    """A clean copy with stable names: station_mv, station_lv, home_N (buses with consumers), node_N."""
    links = {}
    for _, row in src.line.iterrows():
        links.setdefault(int(row.from_bus), []).append(int(row.to_bus))
        links.setdefault(int(row.to_bus), []).append(int(row.from_bus))
    load_buses = set(int(b) for b in src.load.bus)
    names, order, homes, nodes = {mv: "station_mv", lv: "station_lv"}, [], 0, 0
    seen = {lv}
    for first in sorted(links.get(lv, [])):                         # feeder by feeder, breadth-first
        if first in seen:
            continue
        seen.add(first); queue = deque([first])
        while queue:
            bus = queue.popleft(); order.append(bus)
            for nxt in sorted(links.get(bus, [])):
                if nxt not in seen:
                    seen.add(nxt); queue.append(nxt)
    for bus in order:
        if bus in load_buses:
            homes += 1; names[bus] = f"home_{homes}"
        else:
            nodes += 1; names[bus] = f"node_{nodes}"
    if homes > MAX_HOMES or len(names) > MAX_BUSES:
        _row(report, "Size", f"{homes} connection points, {len(names)} buses",
             f"Up to {MAX_HOMES} connection points and {MAX_BUSES} buses are supported.", "block")
        raise ImportRejected(report)

    net = pp.create_empty_network(f_hz=float(src.f_hz), sn_mva=float(src.sn_mva))
    new = {}
    for old in [mv, lv] + order:
        new[old] = pp.create_bus(net, vn_kv=float(src.bus.at[old, "vn_kv"]), name=names[old])
    supply = src.ext_grid.iloc[0]
    pp.create_ext_grid(net, new[mv], vm_pu=float(supply.vm_pu), va_degree=float(supply.va_degree),
                       in_service=bool(supply.in_service), name="external_grid")
    t = src.trafo.iloc[0]
    params = dict(sn_mva=float(t.sn_mva), vn_hv_kv=float(t.vn_hv_kv), vn_lv_kv=float(t.vn_lv_kv),
                  vk_percent=float(t.vk_percent), vkr_percent=float(t.vkr_percent), pfe_kw=float(t.pfe_kw),
                  i0_percent=float(t.i0_percent), shift_degree=float(t.shift_degree))
    params.update(df=float(t.get("df", 1)), parallel=int(t.get("parallel", 1)), in_service=bool(t.in_service))
    taps = [t.get(k) for k in ("tap_min", "tap_max", "tap_pos", "tap_step_percent")]
    if all(v is not None and v == v for v in taps):
        params.update(tap_side=str(t.tap_side) if t.get("tap_side") == t.get("tap_side") else "hv",
                      tap_neutral=int(t.tap_neutral) if t.get("tap_neutral") == t.get("tap_neutral") else 0,
                      tap_min=int(t.tap_min), tap_max=int(t.tap_max), tap_pos=int(t.tap_pos),
                      tap_step_percent=float(t.tap_step_percent), tap_changer_type=t.get("tap_changer_type") if isinstance(t.get("tap_changer_type"), str) else "Ratio",
                      tap_step_degree=float(t.tap_step_degree) if np.isfinite(t.tap_step_degree) else np.nan)
    else:
        _row(report, "Tap changer", "No tap changer data on the transformer", "The 'transformer tap' fix will not be offered.")
    pp.create_transformer_from_parameters(net, new[mv], new[lv], name="transformer_1", **params)
    rows = sorted(src.line.itertuples(), key=lambda r: (order.index(r.to_bus) if r.to_bus in order else -1,
                                                        order.index(r.from_bus) if r.from_bus in order else -1))
    ids = {"bus": {names[i]: source_label(src.bus, i) for i in names},
           "trafo": {"transformer_1": source_label(src.trafo, t.name)},
           "ext_grid": {"external_grid": source_label(src.ext_grid, supply.name)}, "line": {}, "load": {}, "sgen": {}}
    for number, row in enumerate(rows, start=1):
        ids["line"][f"line_{number}"] = source_label(src.line, row.Index)
        cable = getattr(row, "std_type", None)
        pp.create_line_from_parameters(net, new[row.from_bus], new[row.to_bus], name=f"line_{number}",
                                       length_km=float(row.length_km), r_ohm_per_km=float(row.r_ohm_per_km),
                                       x_ohm_per_km=float(row.x_ohm_per_km), c_nf_per_km=float(row.c_nf_per_km),
                                       max_i_ka=float(row.max_i_ka), parallel=int(getattr(row, "parallel", 1)),
                                       df=float(getattr(row, "df", 1)), g_us_per_km=float(getattr(row, "g_us_per_km", 0)),
                                       cable_type=str(cable) if cable == cable and cable else None)
    for number, row in enumerate(sorted(src.load.itertuples(), key=lambda r: int(names[r.bus].split("_")[1])), start=1):
        ids["load"][f"load_{number}"] = source_label(src.load, row.Index)
        pp.create_load(net, new[row.bus], p_mw=float(row.p_mw) * float(getattr(row, "scaling", 1)),
                       q_mvar=float(row.q_mvar) * float(getattr(row, "scaling", 1)), name=f"load_{number}")
    for number, row in enumerate(sorted(src.sgen.itertuples(), key=lambda r: names.get(r.bus, "")), start=1):
        ids["sgen"][f"existing_pv_{number}"] = source_label(src.sgen, row.Index)
        pp.create_sgen(net, new[row.bus], p_mw=float(row.p_mw) * float(getattr(row, "scaling", 1)),
                       q_mvar=float(row.q_mvar) * float(getattr(row, "scaling", 1)), name=f"existing_pv_{number}")
    _row(report, "Connection points", f"{homes} buses with consumers, {nodes} other buses, {len(net.line)} cables",
         "Buses with consumers are the connection points (home_1 … home_N), numbered feeder by feeder.")
    if len(net.sgen):
        _row(report, "Existing generation", f"{len(net.sgen)} generator(s), {net.sgen.p_mw.sum() * 1000:.1f} kW",
             "Treated as existing solar: full output in the high-solar case, none in the high-load case.")
    return net, names, order, ids


def _layout(src, net, names, order, lv, mv, report):
    """Coordinates in metres east/north of the substation: from the file if every bus has one, else drawn."""
    geo = src.bus.get("geo")
    coords = {}
    if geo is not None and geo.notna().all():
        try:
            for i, g in geo.items():
                x, y = json.loads(g)["coordinates"][:2]
                coords[i] = (float(x), float(y))
        except (TypeError, ValueError, KeyError):
            coords = {}
    if coords and all(i in coords for i in names):
        x0, y0 = coords[lv]
        lonlat = all(abs(x) <= 180 and abs(y) <= 90 for x, y in coords.values())
        conv = (lambda x, y: ((x - x0) * 111320 * math.cos(math.radians(y0)), (y - y0) * 110540)) if lonlat else (lambda x, y: (x - x0, y - y0))
        _row(report, "Bus coordinates", f"{len(coords)} of {len(src.bus)} buses have coordinates", "Used as given.")
        return {names[i]: [round(v, 1) for v in conv(*coords[i])] for i in names}, "coordinates from file"
    # Radial tree drawing: each feeder gets an angle range in proportion to its leaves; radius = cable distance.
    children, dist, parent = {}, {lv: 0.0}, {}
    lengths = {}
    for _, row in src.line.iterrows():
        lengths[(int(row.from_bus), int(row.to_bus))] = lengths[(int(row.to_bus), int(row.from_bus))] = float(row.length_km) * 1000
    seen, queue = {lv}, deque([lv])
    while queue:
        bus = queue.popleft()
        for (a, b), length in lengths.items():
            if a == bus and b not in seen:
                seen.add(b); parent[b] = bus; dist[b] = dist[bus] + length
                children.setdefault(bus, []).append(b); queue.append(b)
    leaves = {}
    def count(b):
        leaves[b] = sum(count(c) for c in children.get(b, [])) or 1
        return leaves[b]
    count(lv)
    angle = {}
    def place(b, start, end):
        angle[b] = (start + end) / 2
        cursor = start
        for c in sorted(children.get(b, []), key=lambda c: order.index(c) if c in order else 0):
            share = (end - start) * leaves[c] / leaves[b]
            place(c, cursor, cursor + share); cursor += share
    place(lv, 0.0, 2 * math.pi)
    xy = {"station_lv": [0.0, 0.0], "station_mv": [0.0, 0.0]}
    for b in order:
        r = max(dist[b], 1.0)
        xy[names[b]] = [round(r * math.sin(angle[b]), 1), round(r * math.cos(angle[b]), 1)]
    _row(report, "Bus coordinates", "No coordinates in the file", "Drawn as a radial diagram: distance from the substation follows cable length.", "warn")
    return xy, "drawn schematically from cable lengths"


def _quality(net, report):
    """Check source ratings with source IDs before normalisation changes the tables."""
    blocked = False
    fields = {"bus": ("vn_kv",), "line": ("length_km", "max_i_ka"),
              "trafo": ("sn_mva", "vn_hv_kv", "vn_lv_kv", "vk_percent")}
    for table, columns in fields.items():
        frame = net[table]
        for index, row in frame.iterrows():
            if not row.get("in_service", True):
                continue
            for field in columns:
                value = row.get(field)
                try:
                    valid = math.isfinite(float(value)) and float(value) > 0
                except (TypeError, ValueError):
                    valid = False
                if not valid:
                    _row(report, "Equipment rating", f"{table}[{index}].{field} = {value}",
                         "Provide a finite value greater than zero in the source model.", "block")
                    blocked = True
        if "name" in frame:
            labels = frame["name"].dropna().astype(str)
            duplicates = labels[labels.duplicated(keep=False)]
            if len(duplicates):
                _row(report, "Equipment labels", f"{table}: duplicate labels at source IDs {', '.join(map(str, duplicates.index))}",
                     "Use distinct labels for easier review. Source IDs remain the equipment identifiers.", "warn")
    if blocked:
        raise ImportRejected(report)


def import_network(data: bytes, filename: str, *, preview=False):
    """Return (network_id, report) or raise ImportRejected with the report."""
    report = []
    src = _read(data, filename, report)
    _quality(src, report)
    lv, mv = _clean(src, report)
    try:
        net, names, order, ids = _rebuild(src, lv, mv, report)
    except (ValueError, TypeError, KeyError, IndexError) as exc:
        _row(report, "Parameters", "A required equipment field is invalid", "Check the source parameters and topology.", "block")
        raise ImportRejected(report) from exc
    try:
        engine.preflight(net)
    except ValueError as exc:
        _row(report, "Parameters", str(exc), "Fill in the missing or invalid values in the source data.", "block")
        raise ImportRejected(report)
    xy, layout = _layout(src, net, names, order, lv, mv, report)
    base = engine.solve_case(net)
    if base["status"] != "ok":
        _row(report, "Test calculation", "The power flow does not converge on the data as given",
             "Check cable parameters and load values in the source data.", "block")
        raise ImportRejected(report)
    # Compare the cleaned source against the normalized input under the same operating point.
    # Open/disconnected elements removed earlier are reported separately.
    reference = src
    for table in ("bus", "line", "trafo"):
        for target, label in ids[table].items():
            reference[table].at[int(label["id"]), "name"] = target
    source_base = engine.solve_case(reference)
    metrics = {}
    if source_base["status"] == "ok":
        for collection, field, limit in (("buses", "vm_pu", 1e-5), ("lines", "loading_percent", 0.01),
                                          ("transformers", "loading_percent", 0.01)):
            before = {r["id"]: r[field] for r in source_base[collection]}
            difference = max(abs(r[field] - before[r["id"]]) for r in base[collection])
            metrics[field + "_" + collection] = {"max_abs_delta": difference, "tolerance": limit}
    agrees = bool(metrics) and all(m["max_abs_delta"] <= m["tolerance"] for m in metrics.values())
    _row(report, "Conversion comparison", "Within tolerance" if agrees else "Review differences",
         "; ".join(f"{key}: {value['max_abs_delta']:.5g} (tolerance {value['tolerance']})"
                   for key, value in metrics.items()) or "A matched source case could not be calculated.",
         "info" if agrees else "warn")
    vm = [b["vm_pu"] for b in base["buses"]]
    _row(report, "Test calculation", f"Converged; voltages {min(vm):.3f}–{max(vm):.3f} p.u., busiest cable {max(l['loading_percent'] for l in base['lines']):.1f} %",
         "The file's own load values solve. Study cases are applied on top.")
    stem = (filename or "network").rsplit("/", 1)[-1].rsplit(".", 1)[0][:60]
    homes = sum(1 for n in names.values() if n.startswith("home_"))
    meta = {"name": f"Imported · {stem} · {homes} homes", "description": f"Network imported from '{stem}'. Checked and cleaned as listed in the report.",
            "source": f"Uploaded file {filename}", "report": report, "xy": xy, "layout": layout}
    meta.update(source_sha256=sha256(data).hexdigest(), source_ids=ids, conversion_comparison=metrics)
    return register_upload(net, meta, original=data, accepted=not preview), report
