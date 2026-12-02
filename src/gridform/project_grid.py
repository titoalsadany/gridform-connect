"""The grid of a project at one step: the network with the repairs of the version that made the step applied.

The Grid data view of the project workspace shows it (GET /api/grid-projects/{id}/grid?version=n&step=k): the
transformer after a swap (its catalogue unit from data/equipment.json), the feeders, every cable with its number of
parallel systems, and the repairs with their cost. Read only; no power flow.
"""
from . import engine, network
from .models import Measure
from .project_report import step_states


def _transformer(net, original, repairs):
    trafo, old = net.trafo.iloc[0], original.trafo.iloc[0]
    has_tap = "tap_pos" in net.trafo and trafo.tap_pos == trafo.tap_pos
    size = next((r["measure"]["sn_kva"] for r in reversed(repairs) if r["measure"]["kind"] == "transformer_size"), None)
    unit = engine.catalogue_transformer(size, float(old.vn_hv_kv), float(old.vn_lv_kv)) if size is not None else None
    return {"sn_kva": round(float(trafo.sn_mva) * 1000, 1), "original_sn_kva": round(float(old.sn_mva) * 1000, 1),
            "vk_percent": float(trafo.vk_percent), "vkr_percent": float(trafo.vkr_percent),
            "pfe_kw": float(trafo.pfe_kw), "i0_percent": float(trafo.i0_percent),
            "vn_hv_kv": float(trafo.vn_hv_kv), "vn_lv_kv": float(trafo.vn_lv_kv),
            "tap": {"pos": int(trafo.tap_pos), "min": int(trafo.tap_min), "max": int(trafo.tap_max),
                    "step_percent": float(trafo.tap_step_percent)} if has_tap else None,
            "replaced": unit is not None,
            "catalogue": {"id": unit["id"], "vector_group": unit.get("vector_group"), "source": unit["source"]} if unit else None}


def step_grid(file, n, i):
    """The grid of step i of version n of a project file. IndexError for a version or step it does not have;
    ValueError for repairs the network cannot take."""
    versions = file["versions"]
    if not 0 <= n < len(versions):
        raise IndexError("version")
    states = [v["state"] for v in versions[:n + 1]]
    if not 0 <= i < len(states[-1]["steps"]):
        raise IndexError("step")
    _, made = step_states(states, i)
    network_id, repairs = made["network_id"], list(made["repairs"])
    original = network.build_network(network_id)
    net = network.build_network(network_id)
    engine.apply_measures(net, [Measure.model_validate(r["measure"]) for r in repairs])
    topo = network.topology(network_id)
    parallel = dict(zip(net.line.name.astype(str), net.line.parallel.astype(int)))
    lines = [{"id": l["id"], "from": l["from"], "to": l["to"], "feeder": l["feeder"], "length_m": l["length_m"],
              "cable": l["cable"], "parallel": parallel[l["id"]]} for l in topo["lines"]]
    feeders = [{"id": f["id"], "homes": f["homes"], "length_m": f["length_m"], "far_end_m": f["far_end_m"],
                "load_kw": f["load_kw"], "pv_kw": f["pv_kw"],
                "parallel_m": round(sum(l["length_m"] * (l["parallel"] - 1) for l in lines if l["feeder"] == f["id"]), 1)}
               for f in topo["feeders"]]
    costs = [r.get("cost_eur") for r in repairs]
    step = states[-1]["steps"][i]
    return {"network_id": network_id, "version": n, "step": {"n": i, "kind": step["kind"], "title": step["title"]},
            "transformer": _transformer(net, original, repairs), "feeders": feeders, "lines": lines,
            "totals": {**topo["totals"], "parallel_m": round(sum(f["parallel_m"] for f in feeders), 1)},
            "repairs": repairs, "repairs_cost_eur": None if any(c is None for c in costs) else round(sum(costs), 2)}
