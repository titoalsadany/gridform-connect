"""Build the first external acceptance pack. Run from the repository root."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import pandapower as pp
from gridform.powerfactory import export_snapshot, reference_results


def fixture(*, solar=False, tap=0):
    net = pp.create_empty_network(f_hz=50)
    hv = pp.create_bus(net, vn_kv=20, name='Supply_20kV')
    lv = pp.create_bus(net, vn_kv=.4, name='LV_Bus')
    home = pp.create_bus(net, vn_kv=.4, name='Home_400V')
    pp.create_ext_grid(net, hv, vm_pu=1, va_degree=0, name='Supply')
    pp.create_transformer_from_parameters(net, hv, lv, sn_mva=.4, vn_hv_kv=20, vn_lv_kv=.4,
        vk_percent=6, vkr_percent=1.2, pfe_kw=1.2, i0_percent=.30001, shift_degree=150,
        vector_group='Dyn5', tap_side='hv', tap_neutral=0, tap_min=-2, tap_max=2,
        tap_step_percent=2.5, tap_step_degree=0, tap_pos=tap, tap_changer_type='Ratio',
        name='Transformer_400kVA')
    pp.create_line_from_parameters(net, lv, home, length_km=.1, r_ohm_per_km=.2067,
        x_ohm_per_km=.0804248, c_nf_per_km=830, max_i_ka=.27, name='Cable_100m')
    pp.create_load(net, home, p_mw=.011 if solar else .08,
                   q_mvar=.002 if solar else .02, name='Home_Load')
    if solar:
        pp.create_sgen(net, home, p_mw=.04, q_mvar=0, name='Solar_40kW')
    return net


def build(destination):
    destination.mkdir(parents=True, exist_ok=True)
    entries = []
    for key, solar, tap in [('01_Transformer_Load', False, 0),
                            ('02_Solar_Export', True, 0), ('03_Fixed_Tap', False, -1)]:
        net = fixture(solar=solar, tap=tap)
        dgs, manifest = export_snapshot(net, 'GF_P4_' + key)
        reference = reference_results(net)
        (destination / (key + '.dgs')).write_bytes(dgs.encode('ascii'))
        (destination / (key + '.manifest.json')).write_text(json.dumps(manifest, indent=2))
        (destination / (key + '.pandapower.json')).write_text(pp.to_json(net))
        (destination / (key + '.expected.json')).write_text(json.dumps(reference, indent=2, allow_nan=False))
        home = next(row for row in reference['results']['bus'] if row['name'] == 'Home_400V')
        line, trafo, source = (reference['results'][kind][0] for kind in ('line', 'trafo', 'ext_grid'))
        entries.append({'case': key, 'home_voltage_pu': home['vm_pu'],
            'cable_loading_percent': line['loading_percent'], 'transformer_loading_percent': trafo['loading_percent'],
            'source_p_kw': source['p_mw'] * 1000, 'cable_loss_kw': line['pl_mw'] * 1000,
            'transformer_loss_kw': trafo['pl_mw'] * 1000})
    with (destination / 'expected_results.csv').open('w', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=list(entries[0]))
        writer.writeheader()
        writer.writerows(entries)
    checksums = {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                 for path in sorted(destination.iterdir()) if path.is_file() and path.name != 'SHA256.json'}
    (destination / 'SHA256.json').write_text(json.dumps(checksums, indent=2))
    return entries


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, default=Path('evidence/powerfactory-phase4'))
    args = parser.parse_args()
    print(json.dumps(build(args.output), indent=2))
