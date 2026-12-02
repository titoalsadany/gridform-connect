import pytest
from pydantic import ValidationError

from gridform.models import ConnectionRequest, StudyInput, StudyLimits, UncertaintySweep


@pytest.mark.parametrize("value", [-1, 251, float("nan"), float("inf"), -float("inf")])
def test_invalid_active_power_rejected(value):
    with pytest.raises(ValidationError):
        ConnectionRequest(p_kw=value)


@pytest.mark.parametrize("value", ["house_0", "house_6", "source", ""])
def test_invalid_connection_bus_rejected(value):
    with pytest.raises(ValidationError):
        ConnectionRequest(bus_id=value)


def test_unknown_fields_do_not_disappear():
    with pytest.raises(ValidationError):
        ConnectionRequest(p_mw=0.011)


@pytest.mark.parametrize("limits", [
    {"min_voltage_pu": 1.05, "max_voltage_pu": 1.0},
    {"min_voltage_pu": 1.0, "max_voltage_pu": 1.0},
    {"max_line_loading_percent": 0},
    {"max_transformer_loading_percent": float("nan")},
])
def test_invalid_limits_rejected(limits):
    with pytest.raises(ValidationError):
        StudyLimits(**limits)


@pytest.mark.parametrize("sweep", [
    {"load_scale_min": 1.5, "load_scale_max": 0.5},
    {"load_scale_min": -0.1}, {"samples": 1}, {"samples": 12},
    {"samples": True}, {"samples": 3.0},
])
def test_invalid_sweep_rejected(sweep):
    with pytest.raises(ValidationError):
        UncertaintySweep(**sweep)


def test_study_input_is_immutable():
    study = StudyInput()
    with pytest.raises(ValidationError):
        study.request.p_kw = 100
