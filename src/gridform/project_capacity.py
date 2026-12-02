"""Additional single-connection capacity on an immutable saved project revision.

Every tested power runs all scenario/load samples. Descending enumeration makes
no monotonicity assumption. Results describe one new connection at a time.
"""
from . import engine, health, network
from .models import ConnectionRequest
from .project_report import step_states


def _capacity(file, version, step, bus_id, kind, cap_kw=60):
    if not 0 <= version < len(file['versions']):
        raise IndexError('version')
    states = [v['state'] for v in file['versions'][:version + 1]]
    if not 0 <= step < len(states[-1]['steps']):
        raise IndexError('step')
    _, state = step_states(states, step)
    if bus_id not in network.connection_buses(state['network_id']):
        raise ValueError('Select a connection point in this network')
    if kind not in ('ev', 'pv') or not isinstance(cap_kw, int) or not 1 <= cap_kw <= 60:
        raise ValueError('Choose ev or pv and a whole-kW cap from 1 to 60')
    repairs = health._repairs([r['measure'] for r in state['repairs']])
    devices = [health._device(ConnectionRequest.model_validate({k: v for k, v in r.items() if k != 'id'}),
                              state['decisions'].get(r['id'])) for r in state['requests']]
    info = health._Net(state['network_id'])
    def run(kw):
        added = ConnectionRequest(bus_id=bus_id, kind=kind, p_kw=kw)
        study = health._study(state['network_id'], state['assumption'], [*devices, added], repairs)
        return {'power_kw': kw, 'study_hash': study['provenance']['study_hash'], **health.summary(study, info)}
    baseline = run(0)
    out = {'version': version, 'step': step, 'network_id': state['network_id'], 'assumption': state['assumption'],
           'bus_id': bus_id, 'kind': kind, 'cap_kw': cap_kw, 'step_kw': 1,
           'request_policy': 'Decided powers; undecided requests at requested power; rejected requests at zero.',
           'scope': 'One additional connection. Capacities at different homes cannot be summed.',
           'baseline': baseline, 'capacity_kw': None, 'tested': [], 'unresolved': False}
    if baseline['unresolved'] or not baseline['holds']:
        return {**out, 'unresolved': baseline['unresolved'], 'status': 'unresolved' if baseline['unresolved'] else 'baseline_violations'}
    unresolved = False
    for kw in range(cap_kw, 0, -1):
        trial = run(kw)
        out['tested'].append(trial)
        unresolved |= trial['unresolved']
        if trial['holds']:
            return {**out, 'status': 'unresolved' if unresolved else 'complete',
                    'unresolved': unresolved, 'capacity_kw': None if unresolved else kw, 'verified_feasible_kw': kw,
                    'capped': kw == cap_kw, 'candidate': trial}
    return {**out, 'status': 'unresolved' if unresolved else 'complete',
            'unresolved': unresolved, 'capacity_kw': None if unresolved else 0, 'verified_feasible_kw': 0, 'capped': False}


def capacity(file, version, step, bus_id, kind, cap_kw=60):
    if not 0 <= version < len(file['versions']):
        raise IndexError('version')
    states = [v['state'] for v in file['versions'][:version + 1]]
    if not 0 <= step < len(states[-1]['steps']):
        raise IndexError('step')
    _, state = step_states(states, step)
    key = ['project_capacity', engine.__version__, engine.EQUIPMENT_DIGEST, network.model_fingerprint(network.build_network(state['network_id'])),
           state, version, step, bus_id, kind, cap_kw]
    return health._cached(key, lambda: _capacity(file, version, step, bus_id, kind, cap_kw))
