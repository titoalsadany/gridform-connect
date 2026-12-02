"""Build small native-diagram acceptance files before full-network imports."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import pandapower as pp
from gridform.powerfactory import export_snapshot, reference_results
from build_powerfactory_acceptance import fixture


def minimal():
    net = pp.create_empty_network(f_hz=50)
    source = pp.create_bus(net, vn_kv=.4, name='Supply_400V')
    home = pp.create_bus(net, vn_kv=.4, name='Home_400V')
    pp.create_ext_grid(net, source, vm_pu=1, name='Supply')
    pp.create_line_from_parameters(net, source, home, length_km=.1,
        r_ohm_per_km=.2067, x_ohm_per_km=.0804248, c_nf_per_km=830,
        max_i_ka=.27, name='Cable_100m')
    pp.create_load(net, home, p_mw=.011, q_mvar=.002, name='Home_Load')
    return net


def build(destination):
    destination.mkdir(parents=True, exist_ok=True)
    cases = [('00_Minimal_Diagram', minimal()), ('01_Transformer_Load', fixture()),
             ('02_Solar_Export', fixture(solar=True)), ('03_Fixed_Tap', fixture(tap=-1))]
    for key, net in cases:
        text, manifest = export_snapshot(net, 'GF_Native_' + key)
        (destination / (key + '.dgs')).write_bytes(text.encode('ascii'))
        (destination / (key + '.electrical-only.dgs')).write_bytes(export_snapshot(net, 'GF_Native_' + key, include_diagram=False)[0].encode('ascii'))
        (destination / (key + '.manifest.json')).write_text(json.dumps(manifest, indent=2))
        (destination / (key + '.expected.json')).write_text(json.dumps(reference_results(net), indent=2, allow_nan=False))
        (destination / (key + '.pandapower.json')).write_text(pp.to_json(net))
    (destination / 'START_HERE.txt').write_text('''GRIDFORM native diagram acceptance — import the minimal case first

1. File > Import > DGS Format. Select 00_Minimal_Diagram.dgs.
2. Import into a new project with a unique project name. Do not overwrite your work.
3. Activate its grid and study case if prompted.
4. Open Data Manager > Network Model > Diagrams.
5. Open GRIDFORM single-line diagram. Use Fit to window if needed.
6. Confirm two busbars, one source, one cable and one load appear, connected.
7. Select and move one symbol to confirm it is editable. Do not change electrical parameters.
8. Run balanced AC load flow. Automatic transformer taps OFF; 20 C cable resistance;
   constant-PQ loads; load/generation scaling 100 percent.
9. Print Home_400V voltage magnitude with enough decimals and compare the expected JSON.
10. Send the diagram screenshot, import messages and printed result to continue acceptance.

If import fails, retain the messages. The matching electrical-only file is the
fallback and should be imported into a separate new project.
After case 00 works, repeat 01, 02 and 03 in separate projects. Solar uses a
negative PQ load, so its native symbol is a load; this is intentional.
The external-grid symbol d_net is observed in an upstream fixture from a newer
export target; acceptance in your installation is still required. Other symbol
names and the graphical table fields are observed in the supplied IEEE reference.
The diagram uses native installation label defaults. Dense-network readability
and cross-target rendering are not established by structural tests.
No automatic script is executed and no existing project is modified by this pack.
''', encoding='utf-8')
    hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(destination.iterdir()) if p.is_file() and p.name != 'SHA256.json'}
    (destination / 'SHA256.json').write_text(json.dumps(hashes, indent=2))
    return len(cases)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, default=Path('evidence/native-diagram-acceptance'))
    print(build(parser.parse_args().output))
