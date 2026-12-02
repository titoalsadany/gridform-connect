"""Explicit SI-derived input units; no silent extra fields or non-finite values."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_serializer, model_validator

NETWORK_PATTERN = r"^(five_house_v1|four_bus_example_v1|five_house_v1_reinforced|simbench_rural3_v1|simbench_urban6_v1|simbench_(?:rural3|urban6)_20(?:24|34)_v1|upload_[0-9a-f]{12}(?:[0-9a-f]{20})?)$"

class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, frozen=True, validate_default=True)

class ConnectionRequest(Model):
    kind: Literal["pv", "ev"] = "ev"
    bus_id: str = Field(default="house_5", pattern=r"^(house_[1-5]|benchmark_[23]|home_[1-9]\d{0,2})$")
    p_kw: float = Field(default=11, ge=0, le=250)
    q_kvar: float = Field(default=0, ge=-100, le=100)

class StudyLimits(Model):
    min_voltage_pu: float = Field(default=0.95, gt=0.5, lt=1.5)
    max_voltage_pu: float = Field(default=1.05, gt=0.5, lt=1.5)
    max_line_loading_percent: float = Field(default=100, gt=0, le=200)
    max_transformer_loading_percent: float = Field(default=100, gt=0, le=200)

    @model_validator(mode="after")
    def ordered(self):
        if self.min_voltage_pu >= self.max_voltage_pu:
            raise ValueError("Minimum voltage must be below maximum voltage")
        return self

class UncertaintySweep(Model):
    load_scale_min: float = Field(default=0.8, ge=0, le=3)
    load_scale_max: float = Field(default=1.2, ge=0, le=3)
    samples: int = Field(default=3, ge=2, le=11, strict=True)

    @model_validator(mode="after")
    def ordered(self):
        if self.load_scale_min > self.load_scale_max:
            raise ValueError("load_scale_min must not exceed load_scale_max")
        return self

MAX_MEASURES = 8   # grid measures in one study

CABLE_END = r"^(house_[1-5]|home_[1-9]\d{0,2}|node_[1-9]\d{0,2})$"

class Measure(Model):
    """A change to the network itself, applied to baseline and proposal alike."""
    kind: Literal["tap_step", "parallel_cable", "transformer_size"]
    steps: int = Field(default=0, ge=-2, le=2)
    to_bus: str | None = Field(default=None, pattern=CABLE_END)
    # parallel_cable only: the new cable starts here instead of at the station.
    from_bus: str | None = Field(default=None, pattern=CABLE_END)
    sn_kva: Literal[250, 400, 630, 800, 1000] | None = None

    @model_validator(mode="after")
    def complete(self):
        if self.kind == "tap_step" and self.steps == 0:
            raise ValueError("tap_step needs a non-zero number of steps")
        if self.kind == "parallel_cable" and self.to_bus is None:
            raise ValueError("parallel_cable needs the bus the new cable runs to")
        if self.from_bus is not None and (self.kind != "parallel_cable" or self.from_bus == self.to_bus):
            raise ValueError("from_bus is only for a parallel_cable and must differ from to_bus")
        if (self.kind == "transformer_size") != (self.sn_kva is not None):
            raise ValueError("transformer_size needs sn_kva, and only transformer_size takes it")
        return self

    @model_serializer(mode="wrap")
    def compact(self, handler):
        # Fields added later are left out when unused, so earlier measures and their hashes stay the same.
        data = handler(self)
        return {k: v for k, v in data.items() if not (k in ("from_bus", "sn_kva") and v is None)}

class StudyInput(Model):
    network_id: str = Field(default="five_house_v1", pattern=NETWORK_PATTERN)
    # Requests approved earlier in a queue: part of the network before this request is checked.
    existing: tuple[ConnectionRequest, ...] = Field(default=(), max_length=50)
    measures: tuple[Measure, ...] = Field(default=(), max_length=MAX_MEASURES)
    request: ConnectionRequest = Field(default_factory=ConnectionRequest)
    limits: StudyLimits = Field(default_factory=StudyLimits)
    uncertainty: UncertaintySweep = Field(default_factory=UncertaintySweep)

class ShortCircuitSettings(Model):
    """Planning assumptions of the short-circuit check; none of them is in the network data."""
    feeder_fuse_a: float | None = Field(default=None, ge=16, le=1000)
    connection_fuse_a: float | None = Field(default=None, ge=16, le=1000)
    trip_ratio: float = Field(default=5.0, ge=1, le=20)
    switchgear_ka: float = Field(default=25.0, gt=0, le=100)
    s_sc_max_mva: float = Field(default=250.0, ge=1, le=1000)
    s_sc_min_mva: float = Field(default=100.0, ge=1, le=1000)

    @model_validator(mode="after")
    def ordered(self):
        if self.s_sc_min_mva > self.s_sc_max_mva:
            raise ValueError("s_sc_min_mva must not exceed s_sc_max_mva")
        return self
