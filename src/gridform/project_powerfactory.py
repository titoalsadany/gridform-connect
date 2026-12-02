"""Export every sampled operating case of one immutable workflow step."""
from copy import deepcopy
from io import BytesIO
import json
import math
from zipfile import ZipFile, ZIP_DEFLATED

from . import engine, health, network
from .models import ConnectionRequest
from .project_report import step_states
from .powerfactory import export_snapshot, reference_results


def bundle(file, version=None, step=None, *, include_diagram=True):
    n = len(file['versions']) - 1 if version is None else version
    if not 0 <= n < len(file['versions']):
        raise IndexError('version')
    states = [v['state'] for v in file['versions'][:n + 1]]
    k = len(states[-1]['steps']) - 1 if step is None else step
    if not 0 <= k < len(states[-1]['steps']):
        raise IndexError('step')
    _, state = step_states(states, k)
    repairs = health._repairs([r['measure'] for r in state['repairs']])
    devices = [health._device(ConnectionRequest.model_validate({key: value for key, value in r.items() if key != 'id'}),
                              state['decisions'].get(r['id'])) for r in state['requests']]
    devices = devices or [ConnectionRequest(bus_id=network.connection_buses(state['network_id'])[0], p_kw=0)]
    study = health._study(state['network_id'], state['assumption'], devices, repairs)
    if study['status'] != 'ok':
        raise ValueError('Resolve failed calculations before exporting')
    base = network.build_network(state['network_id'])
    engine.apply_measures(base, repairs)
    scenarios = {s['id']: s for s in network.study_profile(state['network_id'])['scenarios']}
    output, cases = BytesIO(), []
    with ZipFile(output, 'w', ZIP_DEFLATED) as archive:
        for number, case in enumerate(study['cases'], 1):
            scenario = scenarios[case['scenario']]
            net = deepcopy(base)
            multiplier = case['load_multiplier']
            net.load['p_mw'] *= scenario['load_scale'] * multiplier
            net.load['q_mvar'] *= scenario.get('q_load_scale', scenario['load_scale']) * multiplier
            net.sgen[['p_mw', 'q_mvar']] *= scenario['pv_scale']
            if 'source_vm_pu' in scenario:
                net.ext_grid['vm_pu'] = scenario['source_vm_pu']
            for i, device in enumerate(devices):
                engine._add_device(net, device, scenario, f'approved_{i + 1}')
            prefix = f'case_{number:02d}'
            text, manifest = export_snapshot(net, f'GRIDFORM_v{n}_s{k}_{prefix}', include_diagram=include_diagram)
            expected = reference_results(net)
            # Guard exporter reconstruction against drift from production assessment.
            for key in ('buses', 'lines', 'transformers'):
                actual, assessed = expected['summary'][key], case['proposed'][key]
                if len(actual) != len(assessed):
                    raise ValueError('Export inventory differs from assessment')
                for a, b in zip(actual, assessed):
                    if a['id'] != b['id'] or any(not math.isclose(a[f], b[f], rel_tol=1e-10, abs_tol=1e-10) for f in a if f != 'id'):
                        raise ValueError(f'Export differs: {key}: {a} versus {b}')
            archive.writestr(prefix + '.dgs', text.encode('ascii'))
            archive.writestr(prefix + '.manifest.json', json.dumps(manifest, indent=2))
            archive.writestr(prefix + '.expected.json', json.dumps(expected, indent=2, allow_nan=False))
            cases.append({'file': prefix + '.dgs', 'scenario': case['scenario'], 'load_multiplier': multiplier,
                          'dgs_sha256': manifest['sha256'], 'within_limits': case['proposed']['within_limits']})
        archive.writestr('study.json', json.dumps({'version': n, 'step': k, 'state': state,
            'provenance': study['provenance'], 'cases': cases}, indent=2, allow_nan=False))
        archive.writestr('READ_ME.txt', 'PowerFactory snapshot export\n\nImport one .dgs file into a NEW project per case. Activate its grid and study case.\nUse balanced AC load flow, fixed transformer taps (automatic tap adjustment OFF),\nconstant-PQ loads, cable resistance at 20 C, and load/generation scaling 100%.\nCompare against the matching .expected.json. The manifest maps every exported object.\nSolar is represented as negative PQ load. Native diagram included when selected; graphical import acceptance is pending. No inverter controllers are exported.\nEvery file is one operating point, not an annual simulation.\nUndecided requests retain requested power; rejected requests contribute zero.\nThe scenario called n1 uses a stress snapshot, not an equipment outage.\nSmall reference circuits have been checked externally; this complete export needs its own comparison.\n')
    return output.getvalue()
