"""Recalculate matched states of the two public packaged planning histories."""
import hashlib
import json
from pathlib import Path

from gridform import health, network
from gridform.models import ConnectionRequest
from gridform.project_report import step_states

ROOT = Path(__file__).resolve().parents[1]
SELECTIONS = {
    'village-today-stress-test.gridform.json': [(0, 'Original'), (1, 'Baseline repair'), (2, 'Requests added'), (7, 'Final plan')],
    'city-today-checked-reinforcement.gridform.json': [(0, 'Original'), (1, 'Requests added'), (4, 'Final plan')],
}


def reproduce(root=ROOT):
    rows = []
    for name, selections in SELECTIONS.items():
        path = root / 'src/gridform/data/demo_projects' / name
        file = json.loads(path.read_text())
        states = [v['state'] for v in file['versions']]
        for step, label in selections:
            _, state = step_states(states, step)
            repairs = health._repairs([r['measure'] for r in state['repairs']])
            devices = [health._device(ConnectionRequest.model_validate({k:v for k,v in r.items() if k != 'id'}),
                        state['decisions'].get(r['id'])) for r in state['requests']]
            service = {kind: {'requested_kw':sum(r['p_kw'] for r in state['requests'] if r['kind'] == kind),
                              'effective_kw':sum(d.p_kw for d in devices if d.kind == kind)} for kind in ('ev','pv')}
            devices = devices or [ConnectionRequest(bus_id=network.connection_buses(state['network_id'])[0], p_kw=0)]
            result = health._study(state['network_id'], state['assumption'], devices, repairs)
            summary = health.summary(result, health._Net(state['network_id']))
            rows.append({'source':name, 'source_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
                'selected_version':len(states)-1, 'step':step, 'label':label, 'network_id':state['network_id'],
                'assumption':state['assumption'], 'service':service,
                'repair_cost_eur':sum(r['cost_eur'] for r in state['repairs']),
                'state':state, 'summary':summary, 'study':result})
            print(name, step, summary['holds'], flush=True)
    (root / 'evidence/matched-project-research.json').write_text(json.dumps(rows, indent=2, allow_nan=False))
    return rows


if __name__ == '__main__':
    reproduce()
