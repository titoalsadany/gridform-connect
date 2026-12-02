"""Day studies bound to immutable project inputs.

Other EVs share the same daily energy and arrival time. Solar uses the packaged
representative shape. Added devices use unity power factor in the day engine.
These are explicit approximations, not measured customer schedules.
"""
import hashlib
import json
import math

from . import __version__, health, network, timeseries
from .models import ConnectionRequest, Measure
from .project_report import step_states


def _finite_result(value):
    if isinstance(value, dict):
        return all(_finite_result(v) for v in value.values())
    if isinstance(value, (list, tuple)):
        return all(_finite_result(v) for v in value)
    return not isinstance(value, float) or math.isfinite(value)


def simulate(file, version, step, request_id, basis='granted', day='auto',
             ev_energy_kwh=30, ev_start_hour=None, demand_scale=1):
    if not 0 <= version < len(file['versions']):
        raise IndexError('version')
    states = [v['state'] for v in file['versions'][:version + 1]]
    if not 0 <= step < len(states[-1]['steps']):
        raise IndexError('step')
    _, state = step_states(states, step)
    if basis not in ('requested', 'granted'):
        raise ValueError('Choose requested or granted power')
    selected = next((r for r in state['requests'] if r['id'] == request_id), None)
    if selected is None:
        raise ValueError('Select a request present in this saved step')
    request = ConnectionRequest.model_validate({k: v for k, v in selected.items() if k != 'id'})
    decision = state['decisions'].get(request_id)
    effective = health._device(request, decision) if basis == 'granted' else request
    existing = []
    for row in state['requests']:
        if row['id'] == request_id or row['id'] not in state['decisions']:
            continue
        device = health._device(ConnectionRequest.model_validate({k: v for k, v in row.items() if k != 'id'}),
                                state['decisions'][row['id']])
        if device.p_kw > 0:
            existing.append(device)
    metadata = {'version': version, 'step': step, 'request_id': request_id, 'basis': basis,
                'network_id': state['network_id'], 'assumption': state['assumption'],
                'requested_kw': request.p_kw, 'simulated_kw': effective.p_kw,
                'decision': decision, 'repairs': state['repairs'],
                'power_policy': 'Saved decision applied' if basis == 'granted' and decision else 'Requested power',
                'model_hash': network.model_fingerprint(network.build_network(state['network_id'])),
                'engine_version': __version__,
                'settings': {'day': day, 'ev_energy_kwh': ev_energy_kwh, 'ev_start_hour': ev_start_hour,
                             'demand_scale': demand_scale},
                'existing': [d.model_dump(mode='json') for d in existing],
                'undecided_other_requests': [r['id'] for r in state['requests']
                                             if r['id'] != request_id and r['id'] not in state['decisions']],
                'approximations': [
                    'Other decided EVs share the selected daily energy and plug-in time.',
                    'Other decided solar systems use the packaged representative solar shape.',
                    'New connection devices use unity power factor in this day simulation.',
                    'Undecided other requests are excluded; run the joint scenario check for all requested connections.',
                    'The project stress-range setting is recorded but does not scale day profiles. The explicit demand_scale applies.',
                    'The day simulation uses its source-voltage model and packaged quarter-hour profiles.']}
    profiles = timeseries.day_profiles(state['network_id'])
    if profiles is not None:
        metadata['profiles_hash'] = hashlib.sha256(json.dumps(profiles, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    metadata['inputs_hash'] = hashlib.sha256(json.dumps(metadata, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    if effective.p_kw <= 0:
        return {'context': metadata, 'status': 'not_connected', 'simulation': None}
    try:
        result = timeseries.simulate(state['network_id'], effective, day=day,
                                    ev_energy_kwh=ev_energy_kwh, ev_start_hour=ev_start_hour,
                                    demand_scale=demand_scale, control=False, existing=tuple(existing),
                                    measures=tuple(Measure.model_validate(r['measure']) for r in state['repairs']))
    except FloatingPointError as exc:
        raise ValueError('The day calculation could not be completed because the solver encountered a numerical error.') from exc
    if not _finite_result(result):
        raise ValueError('The day calculation returned non-finite results and could not be verified.')
    return {'context': metadata, 'status': 'complete', 'simulation': result}
