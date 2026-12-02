"""Reproducible simultaneous connection studies against one saved project step."""
from typing import Literal
from pydantic import Field, field_validator
from . import health, network
from .models import ConnectionRequest, Model
from .project_report import step_states


class ResearchInput(Model):
    version: int | None = Field(default=None, ge=0)
    step: int | None = Field(default=None, ge=0)
    homes: list[str] = Field(min_length=1, max_length=30)
    kind: Literal['ev', 'pv'] = 'ev'
    powers_kw: list[int] = Field(default=[0, 5, 11, 22], min_length=1, max_length=12)

    @field_validator('homes', 'powers_kw')
    @classmethod
    def unique(cls, values):
        if len(values) != len(set(values)):
            raise ValueError('Values must be unique')
        return values

    @field_validator('powers_kw')
    @classmethod
    def powers(cls, values):
        if any(not 0 <= v <= 60 for v in values):
            raise ValueError('Choose whole-kW powers from 0 to 60')
        return sorted(values)


def study(file, body):
    version = len(file['versions']) - 1 if body.version is None else body.version
    if not 0 <= version < len(file['versions']):
        raise IndexError('version')
    states = [v['state'] for v in file['versions'][:version + 1]]
    step = len(states[-1]['steps']) - 1 if body.step is None else body.step
    if not 0 <= step < len(states[-1]['steps']):
        raise IndexError('step')
    _, state = step_states(states, step)
    if not set(body.homes) <= set(network.connection_buses(state['network_id'])):
        raise ValueError('Select connection points in this network')
    repairs = health._repairs([r['measure'] for r in state['repairs']])
    devices = [health._device(ConnectionRequest.model_validate({k: v for k, v in r.items() if k != 'id'}),
                              state['decisions'].get(r['id'])) for r in state['requests']]
    info = health._Net(state['network_id'])

    def run(power):
        additions = [ConnectionRequest(bus_id=bus, kind=body.kind, p_kw=power) for bus in body.homes] if power else []
        result = health._study(state['network_id'], state['assumption'], [*devices, *additions], repairs)
        return {'power_per_home_kw': power, 'total_additional_kw': power * len(body.homes),
                'study_hash': result['provenance']['study_hash'], **health.summary(result, info)}

    baseline = run(0)
    trials = [baseline if power == 0 else run(power) for power in body.powers_kw]
    feasible = [t['power_per_home_kw'] for t in trials if t['holds']]
    costs = [r.get('cost_eur') for r in state['repairs']]
    return {'version': version, 'step': step, 'network_id': state['network_id'], 'assumption': state['assumption'],
            'homes': body.homes, 'kind': body.kind, 'baseline': baseline, 'trials': trials,
            'largest_tested_feasible_kw_per_home': max(feasible) if feasible else None,
            'status': 'unresolved' if any(t['unresolved'] for t in [baseline, *trials]) else 'complete',
            'repairs_cost_eur': None if any(c is None for c in costs) else sum(costs),
            'scope': 'Equal simultaneous additions at selected homes. Largest feasible value among tested powers only.',
            'request_policy': 'Decided powers; undecided requests at requested power; rejected requests at zero.'}
