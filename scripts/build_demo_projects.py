"""Build the demo project files in src/gridform/data/demo_projects/ from real calculations.

Each demo is made the way the workspace makes a project: version 0 is the original grid; "Use this fix" takes a
grid-health option (its measures, title and cost); the demo requests are read by the server's request-list parser;
a decision is one version. The script stops with an error if a demo does not end where it should.

    PYTHONPATH=src python scripts/build_demo_projects.py
"""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

from gridform import __version__, batch, health, planner, projects, reinforce
from gridform.models import Measure
from gridform.network import build_network

ROOT = Path(__file__).resolve().parents[1]
OUT = projects.DEMO_DIR
VILLAGE, VILLAGE_2034 = "simbench_rural3_v1", "simbench_rural3_2034_v1"


class Demo:
    def __init__(self, name, network_id, assumption):
        self.name, self.network_id, self.assumption = name, network_id, assumption
        self.state = projects.initial_state(network_id, assumption).model_dump(mode="json")
        self.versions = [("Project created", self.state)]

    def save(self, note, **changes):
        step = changes.pop("step")
        state = {**self.state, **changes, "steps": [*self.state["steps"], {"n": len(self.state["steps"]), "note": "", **step}]}
        self.state = projects.ProjectState.model_validate(state).model_dump(mode="json")
        self.versions.append((note, self.state))

    def measures(self):
        return [r["measure"] for r in self.state["repairs"]]

    def use_fix(self, key):
        """Use this fix: the grid-health option with this key, on the grid with the project's repairs."""
        out = health.grid_health(self.network_id, self.assumption, self.measures())
        option = next(o for o in out["options"] if o["key"] == key)
        assert len(option["measures"]) == 1, key
        self.save(f"Grid repair: {option['title']}", step={"kind": "repair", "title": option["title"][:120]},
                  repairs=[*self.state["repairs"], {"measure": option["measures"][0], "reason": "grid", "cost_eur": option["cost_eur"]}])
        return option

    def add_demo_requests(self, file):
        rows, errors = batch.parse_requests((ROOT / "src/gridform/web" / file).read_bytes(), file, self.network_id)
        assert not errors, errors
        added = [{"id": r["id"], **r["request"].model_dump(mode="json")} for r in rows]
        title = f"{len(added)} requests added"
        self.save(f"{title}: Demo requests ({file})", step={"kind": "requests", "title": title, "note": f"Demo requests ({file})"},
                  requests=[*self.state["requests"], *added])

    def repair_for(self, request_id, measure):
        """A fix of a request with a grid measure: the request is accepted as is and the measure joins the repairs."""
        net, costs = build_network(self.network_id), reinforce.checked_costs()
        title, items = planner.measure_cost(net, Measure.model_validate(measure), costs)
        title = f"{title} for {request_id}"
        self.save(f"Decision: {title}", step={"kind": "repair", "title": title[:120]},
                  repairs=[*self.state["repairs"], {"measure": measure, "reason": "requests", "cost_eur": planner._total(items), "for_request": request_id}],
                  decisions={**self.state["decisions"], request_id: {"key": "as_is", "kw": None}})

    def decide(self, request_id, key, kw=None):
        title = {"dim_14a": f"{request_id}: §14a dimming to 4.2 kW", "limit_power": f"{request_id}: limit to {kw or 0:g} kW",
                 "reject": f"{request_id}: reject"}[key]
        self.save(f"Decision: {title}", step={"kind": "decision", "title": title},
                  decisions={**self.state["decisions"], request_id: {"key": key, "kw": 4.2 if key == "dim_14a" else kw}})

    def finalize(self):
        self.save("Finalized", step={"kind": "final", "title": "Finalized"}, finalized=True)

    def check(self):
        requests = [{k: r[k] for k in ("id", "kind", "bus_id", "p_kw", "q_kvar")} for r in self.state["requests"]]
        decisions = {k: v for k, v in self.state["decisions"].items() if v["key"] != "as_is"}
        return health.grid_check(self.network_id, self.assumption, self.measures(), requests, decisions)

    def file(self):
        start = datetime.now(timezone.utc).replace(microsecond=0)
        file = {"format": projects.FILE_FORMAT, "version": projects.FILE_VERSION, "app_version": __version__,
                "project": {"name": self.name, "network_id": self.network_id, "assumption": self.assumption},
                "versions": [{"n": n, "note": note, "created_at": (start + timedelta(minutes=n)).isoformat(), "state": state}
                             for n, (note, state) in enumerate(self.versions)]}
        projects.ProjectFile.model_validate(file)
        return file


def village_today():
    demo = Demo("Village today · stress test", VILLAGE, "stress")
    assert not health.zero_check(VILLAGE, "stress")["baseline"]["holds"]
    assert demo.use_fix("tap_step:-1")["holds"]
    demo.add_demo_requests("sample_requests_village.csv")
    assert not demo.check()["holds_new"]
    demo.repair_for("NA-2619", {"kind": "transformer_size", "sn_kva": 630})
    demo.decide("NA-2611", "dim_14a")
    demo.decide("NA-2613", "limit_power", 15)
    demo.decide("NA-2618", "limit_power", 20)
    assert demo.check()["holds_new"], "the decisions must make the final check hold"
    demo.finalize()
    return demo


def village_2034():
    demo = Demo("Village 2034", VILLAGE_2034, "default")
    assert not health.zero_check(VILLAGE_2034, "default")["baseline"]["holds"]
    demo.use_fix("transformer_size:630")
    assert demo.use_fix("parallel_cable:home_73")["holds"]
    assert health.zero_check(VILLAGE_2034, "default", demo.measures())["baseline"]["holds"]
    return demo


def city_today():
    demo = Demo("City today · connection requests", "simbench_urban6_v1", "stress")
    assert health.zero_check(demo.network_id, demo.assumption)["baseline"]["holds"]
    demo.add_demo_requests("sample_requests_urban.csv")
    return demo


def city_reinforced():
    demo = city_today()
    demo.name = "City today · checked reinforcement"
    assert not demo.check()["summary"]["holds"]
    demo.repair_for("NA-3101", {"kind": "transformer_size", "sn_kva": 800})
    assert not demo.check()["summary"]["holds"]
    demo.repair_for("NA-3101", {"kind": "parallel_cable", "to_bus": "home_34"})
    assert demo.check()["summary"]["holds"]
    demo.finalize()
    return demo


def city_future():
    demo = Demo("City 2034 · transformer study", "simbench_urban6_2034_v1", "stress")
    assert not health.zero_check(demo.network_id, demo.assumption)["baseline"]["holds"]
    assert demo.use_fix("transformer_size:800")["holds"]
    return demo


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for demo in (village_today(), village_2034(), city_today(), city_reinforced(), city_future()):
        path = OUT / f"{projects.slug(demo.name)}.gridform.json"
        path.write_text(json.dumps(demo.file(), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"{path.relative_to(ROOT)}: {len(demo.state['steps'])} steps, {len(demo.versions)} versions")


if __name__ == "__main__":
    main()
