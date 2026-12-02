"""Batch connection-request checks: a list of requests in, one compact verdict per request out.

The file is user input: every row is validated, bad rows are reported and skipped,
and nothing from the file is executed or echoed back unescaped.
"""
import csv
import io
import re

from pydantic import ValidationError

from . import engine
from .models import MAX_MEASURES, ConnectionRequest, Measure, StudyInput, StudyLimits, UncertaintySweep
from .network import build_network, connection_buses, study_profile

MAX_ROWS = 50
MAX_ID = 24            # characters of a request id; a longer one is a row error, not cut
MAX_BYTES = 1_000_000
KIND_ALIASES = {"ev": "ev", "charger": "ev", "wallbox": "ev", "ev charger": "ev",
                "pv": "pv", "solar": "pv", "pv system": "pv"}
HEADER_ALIASES = {"id": "id", "request": "id", "request_id": "id", "kind": "kind", "type": "kind",
                  "bus": "bus", "house": "bus", "connection_point": "bus",
                  "p_kw": "p_kw", "power_kw": "p_kw", "kw": "p_kw", "q_kvar": "q_kvar"}
KIND_LABEL = {"ev": "EV charger", "pv": "PV system"}
HOLDS = "within_limits_all_samples"
# Below this an automatic power limit is not offered: 4.2 kW is the §14a guaranteed minimum for a charger.
MIN_USEFUL_KW = {"ev": 4.2, "pv": 1.0}
# A power chosen by the tool keeps this distance to every limit, so that one request cannot take
# the last bit of the grid and block everything after it. A study setting, not an operator rule.
RESERVE = {"voltage_pu": 0.005, "loading_percent": 5.0}


class BatchError(ValueError):
    """The file as a whole cannot be used."""


def _table(data: bytes, filename: str):
    if len(data) > MAX_BYTES:
        raise BatchError("File is larger than 1 MB.")
    name = (filename or "").lower()
    if name.endswith(".xlsx"):
        from openpyxl import load_workbook
        try:
            sheet = load_workbook(io.BytesIO(data), read_only=True, data_only=True).worksheets[0]
        except Exception as exc:  # corrupt or non-xlsx content
            raise BatchError("The Excel file could not be read.") from exc
        return [["" if c is None else c for c in row] for row in sheet.iter_rows(values_only=True)]
    if name.endswith(".csv"):
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise BatchError("The CSV file must be UTF-8 text.") from exc
        first = text.splitlines()[0] if text.strip() else ""
        delimiter = ";" if first.count(";") > first.count(",") else ","
        return list(csv.reader(io.StringIO(text), delimiter=delimiter))
    raise BatchError("Upload a .csv or .xlsx file.")


def _number(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return float(str(value).strip().replace(",", "."))  # German decimal comma


def _bus(value, network_id="five_house_v1"):
    match = re.fullmatch(r"(?:house|home|haus|h)?[\s_]*([1-9]\d{0,2})", str(value).strip().lower())
    if not match:
        raise ValueError("bus must be a house number, for example 5 or house_5")
    return f"{'house' if network_id.startswith('five_house') else 'home'}_{int(match.group(1))}"


def house_number(bus_id):
    return int(bus_id.rsplit("_", 1)[1])


def parse_requests(data: bytes, filename: str, network_id="five_house_v1"):
    """Return (valid rows, row errors). Raises BatchError when the file itself is unusable."""
    table = [r for r in _table(data, filename) if any(str(c).strip() for c in r)]
    if not table:
        raise BatchError("The file is empty.")
    header = [HEADER_ALIASES.get(str(c).strip().lower()) for c in table[0]]
    missing = {"kind", "bus", "p_kw"} - set(header)
    if missing:
        raise BatchError("Missing column(s): " + ", ".join(sorted(missing)) + ". Expected: id, kind, bus, p_kw.")
    if len(table) - 1 > MAX_ROWS:
        raise BatchError(f"At most {MAX_ROWS} requests per file.")
    allowed, rows, errors, seen = set(connection_buses(network_id)), [], [], set()
    for number, raw in enumerate(table[1:], start=2):
        cells = {key: raw[i] for i, key in enumerate(header) if key and i < len(raw)}
        ident = re.sub(r"[^A-Za-z0-9_-]", "", str(cells.get("id", "")).strip()) or f"R{number - 1}"
        try:
            if len(ident) > MAX_ID:
                ident = ident[:MAX_ID]
                raise ValueError(f"id is longer than {MAX_ID} characters")
            if ident in seen:
                raise ValueError("duplicate id")
            kind = KIND_ALIASES.get(str(cells.get("kind", "")).strip().lower())
            if kind is None:
                raise ValueError("kind must be ev or pv")
            bus = _bus(cells.get("bus", ""), network_id)
            if bus not in allowed:
                raise ValueError("this connection point is not in the network model")
            q = cells.get("q_kvar", "")
            request = ConnectionRequest(kind=kind, bus_id=bus, p_kw=_number(cells.get("p_kw", "")),
                                        q_kvar=_number(q) if str(q).strip() else 0)
        except ValidationError as exc:
            errors.append({"row": number, "id": ident, "message": exc.errors()[0]["msg"]})
        except ValueError as exc:
            message = str(exc) if "could not convert" not in str(exc) else "p_kw must be a number"
            errors.append({"row": number, "id": ident, "message": message})
        else:
            seen.add(ident)
            rows.append({"id": ident, "request": request})
    return rows, errors


def _compact(case):
    """A case's values, rounded for display, and in out the indices of the buses, lines and transformers outside a
    limit, judged on the unrounded values (0.89996 p.u. shows as 0.9000 but is outside a 0.90 limit)."""
    out = {(v["kind"].split("_")[0], v["element"]) for v in case["violations"]}
    return {"V": [round(b["vm_pu"], 4) for b in case["buses"]],
            "L": [round(line["loading_percent"], 1) for line in case["lines"]],
            "T": round(case["transformers"][0]["loading_percent"], 1),
            "loss": round(case["power_balance"]["loss_kw"], 2),
            "src": round(case["power_balance"]["source_kw"], 2),
            "ok": bool(case["within_limits"]),
            "out": {key: [i for i, x in enumerate(case[table]) if (kind, x["id"]) in out]
                    for key, table, kind in (("V", "buses", "voltage"), ("L", "lines", "line"), ("T", "transformers", "transformer"))}}


# Short case keys in batch results; clients split them at the one underscore ("<case>_<load multiplier>").
CASE_KEYS = {"high_demand": "last", "high_generation": "pv", "n1_high_demand": "n1", "high_wind": "hW",
             "high_demand_high_pv": "hPV", "low_demand_high_wind": "lW"}


def _key(case):
    prefix = CASE_KEYS.get(case["scenario"], case["scenario"])
    return prefix + "_" + str(case["load_multiplier"])


def run_batch(rows, errors=(), limits=None, network_id="five_house_v1", mode="independent", applied=(), sweep=None):
    """Run the engine once per row and summarise.

    sweep: the load samples of every study (a project's load assumption); None takes the network's default range.

    applied: grid measures (a project's repairs) in the grid every request is checked on, baseline and proposal alike;
    every variant then names them in measures.

    independent: every request is checked alone on today's network.
    queue: requests are handled in file order, as a grid operator handles them by arrival.
    A request that fits in every tested case is approved and becomes part of the network
    for every later request; one that does not is not added.
    auto: the queue, and the tool resolves what it can on its own, in this order:
      1. a free grid-side setting: one transformer tap step, if the request then fits in every
         case together with everything approved before; the step stays for all later requests;
      2. a customer-side limit: the largest power that fits with a planning reserve;
      3. otherwise the request is not approved and the tool reports whether a second cable would fit.
    Whatever is chosen is checked again with the full engine before it is approved.
    """
    if mode not in ("independent", "queue", "auto"):
        raise ValueError("mode must be independent, queue or auto")
    queued = mode != "independent"
    resolved_count = 0
    pre = list(applied)                            # given grid measures, in every study
    adopted = []                                   # measures taken by auto mode, valid for every later request
    trafo = build_network(network_id).trafo.iloc[0]
    has_tap = "tap_pos" in trafo.index and trafo.tap_pos == trafo.tap_pos

    def assess(req, existing, measures):
        return engine.assess(StudyInput(network_id=network_id, request=req, limits=limits, uncertainty=sweep,
                                        existing=existing, measures=tuple(measures)))
    approved = []
    profile = study_profile(network_id)
    limits = limits or StudyLimits(**profile["limits"])
    sweep = sweep or UncertaintySweep(**profile["sweep"])
    base, variants, order = {}, {}, []
    counts = {"within": 0, "mixed": 0, "violation": 0, "indeterminate": 0}
    meta = {}
    for row in rows:
        request = row["request"]
        existing = tuple(r for _, r in approved) if queued else ()
        applied = pre + adopted                    # the grid this request is checked on
        result = assess(request, existing, applied)
        robustness = result["summary"]["robustness"]
        resolution = None
        if mode == "auto" and result["status"] == "ok" and robustness != HOLDS:
            from .fixes import _largest_power              # fixes imports this module
            resolution = {"requested_kw": request.p_kw, "approved_kw": None, "method": "none", "verdict_before": robustness,
                          "min_useful_kw": MIN_USEFUL_KW[request.kind], "reserve": RESERVE}
            voltages = [b["vm_pu"] for c in result["cases"] for b in c["proposed"]["buses"]]
            low, high = min(voltages) < limits.min_voltage_pu, max(voltages) > limits.max_voltage_pu
            step = -1 if low and not high else 1 if high and not low else 0
            # A study takes at most MAX_MEASURES grid measures: with that many given, no tap step or cable is tried.
            room = len(applied) < MAX_MEASURES
            if step and room and has_tap and not adopted and not any(m.kind == "tap_step" for m in pre) and int(trafo.tap_min) <= int(trafo.tap_pos) + step <= int(trafo.tap_max):
                tap = Measure(kind="tap_step", steps=step)
                trial = assess(request, existing, pre + [tap])
                if trial["summary"]["robustness"] == HOLDS:      # holds in every case, with everything approved before
                    adopted.append(tap)
                    applied, result, robustness = pre + [tap], trial, HOLDS
                    resolution.update(method="tap_step", approved_kw=request.p_kw, tap_steps=step,
                                      tap_percent=float(trafo.tap_step_percent))
                    resolved_count += 1
            tight = StudyLimits(min_voltage_pu=limits.min_voltage_pu + RESERVE["voltage_pu"],
                                max_voltage_pu=limits.max_voltage_pu - RESERVE["voltage_pu"],
                                max_line_loading_percent=limits.max_line_loading_percent - RESERVE["loading_percent"],
                                max_transformer_loading_percent=limits.max_transformer_loading_percent - RESERVE["loading_percent"])
            best = None if resolution["method"] != "none" else _largest_power(request, tight, network_id, existing, applied, sweep)
            if best and best["p"] >= MIN_USEFUL_KW[request.kind]:
                scale = best["p"] / request.p_kw
                request = request.model_copy(update={"p_kw": best["p"], "q_kvar": request.q_kvar * scale})
                result = assess(request, existing, applied)          # the answer is checked again at the real limits
                robustness = result["summary"]["robustness"]
                resolution.update(method="limit_power", approved_kw=request.p_kw)
                resolved_count += robustness == HOLDS
            elif resolution["method"] == "none" and room and not network_id.startswith("five_house"):
                cable = assess(request, existing, applied + [Measure(kind="parallel_cable", to_bus=request.bus_id)])
                resolution["second_cable_fits"] = cable["summary"]["robustness"] == HOLDS
            if resolution["method"] == "none":
                block = min((c["proposed"]["controlling_constraint"] for c in result["cases"]), key=lambda c: c["normalized_margin"])
                resolution["blocked_by"] = {"kind": block["kind"], "element": block["element"], "value": round(block["value"], 4)}
        counts[{"within_limits_all_samples": "within", "mixed_across_samples": "mixed",
                "violation_all_samples": "violation"}.get(robustness, "indeterminate")] += 1
        cases, own_base = {}, {}
        if result["status"] == "ok":
            for case in result["cases"]:
                cases[_key(case)] = _compact(case["proposed"])
                own_base[_key(case)] = _compact(case["baseline"])
                if not existing and not adopted:
                    base.setdefault(_key(case), own_base[_key(case)])
        house = house_number(request.bus_id)
        variants[row["id"]] = {"bus": request.bus_id, "kind": request.kind, "p": request.p_kw, "q": request.q_kvar,
                               "label": f"{request.p_kw:g} kW {KIND_LABEL[request.kind]} at House {house}",
                               "hash": result["provenance"]["study_hash"][:8], "rob": robustness, "cases": cases}
        if resolution:
            variants[row["id"]]["resolution"] = resolution
        if pre and not queued:
            variants[row["id"]]["measures"] = [m.model_dump(mode="json") for m in applied]
        if queued:
            variants[row["id"]].update(position=len(order) + 1, base=own_base, measures=[m.model_dump(mode="json") for m in applied],
                                       existing=[{"id": i, **r.model_dump()} for i, r in approved],
                                       approved=robustness == HOLDS)
            if robustness == HOLDS:
                approved.append((row["id"], request))
        order.append(row["id"])
        meta = {"engine": result["provenance"]["engine_version"],
                "pandapower": result["provenance"]["pandapower_version"], "network": network_id}
    order = [k for k in order if variants[k]["cases"]] or order
    if not base:        # auto mode changed the grid before the first request: use the first grid that was calculated
        base = next((v["base"] for v in variants.values() if v.get("base")), {})
    return {"base": base, "variants": variants, "order": order, "errors": list(errors),
            "adopted_measures": [m.model_dump(mode="json") for m in adopted],
            "summary": {"total": len(variants), **counts, **({"approved": len(approved)} if queued else {}),
                        **({"resolved": resolved_count} if mode == "auto" else {})}, "mode": mode,
            "limits": limits.model_dump(), "meta": meta,
            "verdict_label": "Engineering review required; no connection approval."}
