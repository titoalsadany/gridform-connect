"""Recalculate baseline results for the six packaged SimBench snapshots."""
import json
from pathlib import Path
from gridform import health, network

rows = []
for network_id in network.SIMBENCH:
    study = health._study(network_id, 'stress', [], [])
    proposed = [case['proposed'] for case in study['cases']]
    rows.append({'network_id': network_id, 'assumption': 'stress',
        'study_hash': study['provenance']['study_hash'], 'scenarios': study['provenance']['scenarios'],
        'status': study['status'], 'all_sampled_cases_hold': all(c['within_limits'] for c in proposed),
        'minimum_voltage_pu': min(b['vm_pu'] for c in proposed for b in c['buses']),
        'maximum_voltage_pu': max(b['vm_pu'] for c in proposed for b in c['buses']),
        'maximum_cable_loading_percent': max(b['loading_percent'] for c in proposed for b in c['lines']),
        'maximum_transformer_loading_percent': max(b['loading_percent'] for c in proposed for b in c['transformers'])})
Path('evidence/simbench-baseline-research.json').write_text(json.dumps(rows, indent=2, allow_nan=False))
print(json.dumps(rows, indent=2))
