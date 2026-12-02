"""A reproducible charging study with explicit limits and service assumptions."""
from typing import Literal

from pydantic import Field, model_validator

from . import engine, network
from .models import ConnectionRequest, Measure, Model, NETWORK_PATTERN, StudyInput


class ChargingWindow(Model):
    arrive: float = Field(ge=0, lt=24)
    depart: float = Field(ge=0, lt=24)
    label: str = Field(min_length=1, max_length=40)

    @property
    def hours(self):
        """Plugged-in time; a window may cross midnight, and equal times mean a full day."""
        return (self.depart - self.arrive) % 24 or 24


class ChargingCase(Model):
    label: str | None = Field(default=None, max_length=60)
    network_id: str = Field(default="five_house_v1", pattern=NETWORK_PATTERN)
    bus_id: str = "house_5"
    vehicles: int = Field(default=2, ge=1, le=8)
    future_vehicles: int = Field(default=4, ge=1, le=8)
    charger_kw: float = Field(default=11, gt=0, le=22)
    energy_kwh: float = Field(default=12, gt=0, le=120)
    # Kept for runs saved before windows existed: it becomes one evening window from 18:00.
    hours: float | None = Field(default=None, gt=0, le=24)
    windows: tuple[ChargingWindow, ...] = Field(
        default=(ChargingWindow(arrive=18, depart=2, label="Evening"),), min_length=1, max_length=4)
    managed_kw: float = Field(default=4, gt=0, le=176)
    combined_kw: float = Field(default=6, gt=0, le=176)
    demand_low: float = Field(default=0.8, ge=0, le=2)
    demand_high: float = Field(default=1.2, ge=0, le=2)
    cable_cost_eur: float = Field(default=12000, ge=0, le=10_000_000)
    measured_fields: tuple[str, ...] = Field(default=(), max_length=20)

    @model_validator(mode="before")
    @classmethod
    def windows_from_hours(cls, data):
        if isinstance(data, dict) and data.get("windows") is None:
            hours = data.get("hours")
            hours = 8 if hours is None else hours
            if isinstance(hours, (int, float)) and not isinstance(hours, bool):
                data = {**data, "windows": [{"arrive": 18, "depart": round((18 + hours) % 24, 4), "label": "Evening"}]}
        return data

    @model_validator(mode="after")
    def validate_ranges(self):
        if self.future_vehicles < self.vehicles or self.demand_high < self.demand_low:
            raise ValueError("Future vehicle count and high demand must be at least their starting values.")
        unknown = set(self.measured_fields) - set(PROVENANCE_FIELDS)
        if unknown:
            raise ValueError(f"Unknown measured input: {', '.join(sorted(unknown))}.")
        ConnectionRequest(bus_id=self.bus_id)
        return self


# Inputs whose source (measured or assumed) is recorded with each result.
PROVENANCE_FIELDS = tuple(name for name in ChargingCase.model_fields if name not in {"label", "measured_fields"})

OPTION_NAMES = {"full_power": "Full power", "managed": "Managed charging", "cable": "Parallel cable",
                "cable_managed": "Cable + managed charging"}
STATUS_TEXT = {"mixed_across_samples": "exceeds a grid limit in some sampled cases",
               "violation_all_samples": "exceeds a grid limit in every sampled case",
               "indeterminate": "has grid calculations that failed"}


def worst_constraint(cases):
    found = [case["constraint"] for case in cases if case.get("constraint")]
    return min(found, key=lambda c: c["normalized_margin"], default=None)


def binding(cases):
    """The tightest limit across sampled cases. Margin is negative when the limit is violated."""
    worst = worst_constraint(cases)
    return worst and {key: worst[key] for key in ("element", "kind", "value", "limit", "margin", "unit")}


def demand_verdicts(cases):
    """Grid verdict per demand sample across all operating scenarios; None if a calculation failed."""
    verdicts = {}
    for case in cases:
        previous, ok = verdicts.get(case["demand"], True), case["within_limits"]
        verdicts[case["demand"]] = None if previous is None or ok is None else previous and ok
    return verdicts


def recommend(options):
    """Cheapest option within limits in every sample that meets the energy target in every window."""
    passing = [o for o in options
               if o["grid"]["status"] == "within_limits_all_samples"
               and o["service_met"]]
    if passing:
        # min() keeps the first of equal keys, so remaining ties follow the option order.
        best = min(passing, key=lambda o: (o["investment_eur"] or 0, -o["power_kw"]))
        cost = f"an investment of {best['investment_eur']:,.0f} EUR" if best["investment_eur"] else "no investment"
        return {"option": best["option"], "reason": (
            f"{OPTION_NAMES[best['option']]} at {best['power_kw']:g} kW is the lowest-cost option that stays within grid "
            f"limits in every sampled case and delivers {best['requested_kwh_per_car']:g} kWh per car in every "
            f"arrival window, with {cost}.")}
    problems = []
    for o in options:
        issues = []
        if o["grid"]["status"] != "within_limits_all_samples":
            issues.append(STATUS_TEXT.get(o["grid"]["status"], "is not within grid limits in every sampled case"))
        for window in o["windows"]:
            if not window["service_met"]:
                issues.append(f"delivers {window['delivered_kwh_per_car']:g} of {o['requested_kwh_per_car']:g} kWh "
                              f"per car in the {window['label']} window")
        problems.append(f"{OPTION_NAMES[o['option']]} {' and '.join(issues)}")
    return {"option": None,
            "reason": "No option passes both the grid check and the energy target: " + "; ".join(problems) + "."}


def compare(spec, cancelled):
    def grid(kw, upgrade=False):
        if cancelled():
            raise InterruptedError
        study = StudyInput(
            network_id=spec.network_id, request={"bus_id": spec.bus_id, "p_kw": kw},
            limits=network.study_profile(spec.network_id)["limits"],
            measures=(Measure(kind="parallel_cable", to_bus=spec.bus_id),) if upgrade else (),
            uncertainty={"load_scale_min": spec.demand_low, "load_scale_max": spec.demand_high, "samples": 3},
        )
        result = engine.assess(study)
        cases = []
        for case in result["cases"]:
            state = case["proposed"]
            cases.append({
                "scenario": case["scenario"], "demand": case["load_multiplier"],
                "within_limits": state.get("within_limits"),
                "constraint": state.get("controlling_constraint"),
                "violations": state.get("violations", []),
            })
        return {"hash": result["provenance"]["study_hash"], "status": result["summary"]["robustness"],
                "cases": cases, "next_information": result["summary"]["next_information"],
                "study_input": study.model_dump(mode="json"),
                "model_hash": result["provenance"]["network"]["model_hash"],
                "solver": result["provenance"]["solver"],
                "engine_version": result["provenance"]["engine_version"],
                "pandapower_version": result["provenance"]["pandapower_version"]}

    baseline = grid(0)
    baseline["binding"] = binding(baseline["cases"])
    stages = []
    for stage, count in (("today", spec.vehicles), ("future", spec.future_vehicles)):
        full = count * spec.charger_kw
        rows = []
        for name, kw, upgrade in (("full_power", full, False),
                                   ("managed", min(full, spec.managed_kw), False),
                                   ("cable", full, True),
                                   ("cable_managed", min(full, spec.combined_kw), True)):
            result = grid(kw, upgrade)
            # Within each arrival/departure window identical vehicles share power equally.
            windows = []
            for window in spec.windows:
                delivered = round(min(spec.energy_kwh, kw * window.hours / count), 3)
                windows.append({"label": window.label, "arrive": window.arrive, "depart": window.depart,
                                "hours": window.hours, "delivered_kwh_per_car": delivered,
                                "service_met": delivered >= spec.energy_kwh - 1e-9})
            rows.append({"option": name, "grid": result, "power_kw": kw, "binding": binding(result["cases"]),
                         "requested_kwh_per_car": spec.energy_kwh,
                         "delivered_kwh_per_car": min(w["delivered_kwh_per_car"] for w in windows),
                         "service_met": all(w["service_met"] for w in windows), "windows": windows,
                         "investment_eur": spec.cable_cost_eur if upgrade else None})
        demands = sorted({case["demand"] for case in rows[0]["grid"]["cases"]})
        matrix = {}
        for row in rows:
            verdicts = demand_verdicts(row["grid"]["cases"])
            matrix[row["option"]] = [[{"grid_ok": verdicts.get(demand), "energy_met": window["service_met"]}
                                      for window in row["windows"]] for demand in demands]
        tightest = [row for row in rows if row["binding"]]
        tightest = min(tightest, default=None, key=lambda row: worst_constraint(row["grid"]["cases"])["normalized_margin"])
        stages.append({"stage": stage, "vehicles": count, "options": rows,
                       "binding": tightest and {**tightest["binding"], "option": tightest["option"]},
                       "scenario_grid": {"demand": demands, "windows": [w.label for w in spec.windows], "options": matrix},
                       "recommendation": recommend(rows)})
    measured = set(spec.measured_fields)
    return {"input": spec.model_dump(mode="json"), "baseline": baseline, "stages": stages,
            "input_provenance": {name: "measured" if name in measured else "assumed" for name in PROVENANCE_FIELDS},
            "assumptions": [
                "All vehicles connect at one bus and share power equally within each arrival/departure window. "
                "The energy target counts as met only if every window delivers it.",
                "Energy is a connector-side estimate at constant power. Charging losses and background demand over time are excluded.",
                "The AC solver checks sampled demand and solar cases at the option's maximum charging power.",
                "Managed charging here is a voluntary site power cap. Management hardware and operating costs are excluded.",
                "The cable option models a parallel path to the selected connection point. Its cost is user supplied.",
                "The combined option adds the same parallel cable and a site power cap; it carries the cable cost.",
                "The recommendation is the cheapest option that passes the grid check in every sampled case and the energy "
                "target in every window, preferring less curtailment at equal cost. It is not a connection approval.",
            ]}


class CaseReview(Model):
    decision: Literal["checked", "needs_changes"]
    note: str = Field(min_length=3, max_length=2000)


class CaseDecision(Model):
    stage: Literal["today", "future"]
    option: str = Field(min_length=1, max_length=40)
    note: str | None = Field(default=None, max_length=2000)
