"""Generate both public explanation pages from checked-in evidence.

Run from the checkout. No network, calculations or private project data needed.
"""
from html import escape
import json
import math
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
CSS = '''
:root{--ink:#16161d;--muted:#5c5c6b;--accent:#6d4bd0;--line:#e4e2ec;--card:#f7f6fb}
*{box-sizing:border-box}body{font:16px/1.65 system-ui,sans-serif;color:var(--ink);margin:0;background:#fff}
main{max-width:1040px;margin:auto;padding:40px 22px 80px}h1{line-height:1.15;font-size:2.5rem}h2{margin-top:42px}
p{max-width:78ch}.lede,.muted{color:var(--muted)}nav{border-bottom:1px solid var(--line);padding:16px 22px;display:flex;flex-wrap:wrap;gap:24px}
a{color:var(--accent)}.card{padding:18px 22px;background:var(--card);border-left:3px solid var(--accent);margin:18px 0}
.pending{border-left-color:#b35d00}.table{overflow:auto}table{border-collapse:collapse;width:100%;font-size:.9rem}
th,td{padding:10px;text-align:left;border-bottom:1px solid var(--line)}code{overflow-wrap:anywhere;font-size:.85em}pre{white-space:pre-wrap}
.flow{display:flex;flex-wrap:wrap;gap:12px}.flow span{padding:10px;background:var(--card);border:1px solid var(--line)}
@media print{main{max-width:none;padding:0}nav{display:none}.table{overflow:visible}table{font-size:8pt}.card{break-inside:avoid}}
'''


def shell(title, body):
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>GRIDFORM · {escape(title)}</title><style>{CSS}</style></head><body>
<nav aria-label="Project documentation"><strong>GRIDFORM Connect</strong><a href="project-overview.html">What is GRIDFORM?</a><a href="research-evidence.html">Research &amp; Evidence</a></nav>
<main><h1>{escape(title)}</h1>{body}<footer><p class="muted">Mohamed Khaled · ongoing learning and research project. AI assists implementation, review and documentation. SimBench and pandapower retain their upstream authorship.</p></footer></main></body></html>\n'''


def table(headers, rows):
    return '<div class="table"><table><thead><tr>' + ''.join(f'<th scope="col">{escape(h)}</th>' for h in headers) + '</tr></thead><tbody>' + ''.join('<tr>' + ''.join(f'<td>{escape(str(v))}</td>' for v in row) + '</tr>' for row in rows) + '</tbody></table></div>'


def load_evidence(root):
    baseline = json.loads((root / 'evidence/simbench-baseline-research.json').read_text())
    if len(baseline) != 6 or len({r['network_id'] for r in baseline}) != 6:
        raise ValueError('Expected the six packaged baseline studies')
    for row in baseline:
        if row['status'] != 'ok' or not re.fullmatch('[a-f0-9]{64}', row['study_hash']):
            raise ValueError('Incomplete baseline evidence')
        for field in ('minimum_voltage_pu', 'maximum_voltage_pu', 'maximum_transformer_loading_percent'):
            if not math.isfinite(row[field]):
                raise ValueError('Non-finite research evidence')
    record = (root / 'evidence/powerfactory-phase4-user-results.md').read_text()
    observed = [[c.strip() for c in line.strip('|').split('|')]
                for line in record.splitlines() if line.startswith('| 0')]
    if len(observed) != 6:
        raise ValueError('Missing external observations')
    return baseline, observed


def matched_history(root):
    rows = json.loads((root / 'evidence/matched-project-research.json').read_text())
    if len(rows) != 7:
        raise ValueError('Missing matched planning states')
    values = []
    for row in rows:
        summary = row['summary']
        quantity = lambda key: 'unresolved' if summary[key] is None else f"{summary[key]['value']:.4f}"
        ev, pv = row['service']['ev'], row['service']['pv']
        values.append([row['source'].split('-')[0], row['label'], row['assumption'],
                       'yes' if summary['holds'] else ('unresolved' if summary['unresolved'] else 'no'),
                       quantity('vmin'), quantity('vmax'), quantity('transformer_loading'),
                       f"{ev['requested_kw']:g} / {ev['effective_kw']:g}",
                       f"{pv['requested_kw']:g} / {pv['effective_kw']:g}",
                       f"{row['repair_cost_eur']:,.0f}"])
    content = '<h2>Matched saved planning histories</h2><p>These are recalculated public example histories, not universal best plans. Each row resolves its saved step. Compare states within the same project and assumptions. Power columns show requested / effective connection rating, not energy or simultaneous consumption.</p>'
    content += table(['Project', 'State', 'Assumption', 'All cases hold', 'LV V min p.u.', 'LV V max p.u.', 'Max transformer %', 'EV requested / effective kW', 'PV requested / effective kW', 'Cumulative repair cost EUR'], values)
    village = next(r for r in rows if r['source'].startswith('village') and r['label'] == 'Final plan')
    ev, pv = village['service']['ev'], village['service']['pv']
    content += f"<article class=\"card\"><h3>A feasible plan can include reduced service</h3><p>The village final state passes with EV connection ratings reduced from {ev['requested_kw']:g} to {ev['effective_kw']:g} kW and PV ratings from {pv['requested_kw']:g} to {pv['effective_kw']:g} kW. Its assumed cumulative repair cost is EUR {village['repair_cost_eur']:,.0f}. A passing verdict alone must not be presented as delivery of every requested rating, or a saving against an alternative with more service.</p></article>"
    return content


def render(root=ROOT):
    baseline, observed = load_evidence(root)
    failures = [r for r in baseline if not r['all_sampled_cases_hold']]
    by_id = {r['network_id']: r for r in baseline}
    rural24 = by_id['simbench_rural3_2024_v1']['maximum_transformer_loading_percent']
    rural34 = by_id['simbench_rural3_2034_v1']['maximum_transformer_loading_percent']
    rows = [[r['network_id'], 'yes' if r['all_sampled_cases_hold'] else 'no',
             f"{r['minimum_voltage_pu']:.4f}", f"{r['maximum_voltage_pu']:.4f}",
             f"{r['maximum_transformer_loading_percent']:.1f}"] for r in baseline]
    body = '''<p class="lede">What we can learn from six public benchmark networks, and what the evidence still leaves open.</p>
<h2>The question and method</h2><p>How does a selected low-voltage network respond to demand, solar and additional connections? The baseline screen uses balanced AC snapshot calculations and the saved stress demand sweep. Chosen voltage and equipment limits are study assumptions. These results are simulated benchmark cases, not measurements, forecasts or an operator approval.</p>'''
    body += table(['Packaged model', 'All sampled cases hold', 'V min (p.u.)', 'V max (p.u.)', 'Max transformer loading (%)'], rows)
    body += f'''<h2>Findings and engineering implications</h2>
<article class="card"><h3>1 · Diagnose the original grid first</h3><p>{len(failures)} of {len(baseline)} packaged grids violate at least one selected threshold before any new request. An inherited violation must be distinguished from the change caused by a customer. A failed baseline needs review before an unconditional capacity claim.</p><p>{escape(', '.join(r['network_id'] for r in failures))}</p></article>
<article class="card"><h3>2 · Scenario assumptions change the reinforcement question</h3><p>The rural model's maximum transformer loading is {rural24:.1f}% in the 2024 scenario and {rural34:.1f}% in the 2034 scenario. These are scenario comparisons, not a forecast of an actual village. Reducing transformer loading alone does not establish that all bus voltages and cables pass.</p></article>
<article class="card"><h3>3 · A representative day asks a different question</h3><p>A stress snapshot checks simultaneous assumed power. A day study checks energy delivery during the selected plug-in window. Different answers can both be consistent when their inputs differ. Record delivered energy, missing energy and time outside limits alongside the assumptions.</p></article>
<article class="card"><h3>4 · Compare physical quantities before reporting percentages</h3><p>The observed solar-case cable loading is 15.54% versus pandapower's 15.4752%. A voltage-related reporting convention is a plausible explanation; the rounded loading report does not prove it. Obtain unrounded terminal currents, apparent powers and ratings, and verify the loading definition before declaring the discrepancy resolved. The three observed home voltages are within 0.0001 p.u.</p></article>
<h2>External PowerFactory observations</h2><p>Three small reference circuits were imported and calculated by Mohamed. Values below are transcribed observations, distinct from pandapower predictions. The technical record preserves settings and the exact environment.</p>'''
    body = body.replace('<h2>External PowerFactory observations</h2>', matched_history(root) + '<h2>External PowerFactory observations</h2>')
    body += table(['Test', 'Quantity', 'PowerFactory', 'pandapower', 'Difference', 'Status'], observed)
    body += '''<p class="card pending"><strong>Pending, not passed:</strong> complete-city numerical comparison and native diagram import/editability acceptance. Structural export tests do not establish that PowerFactory renders the diagram correctly.</p>
<h2>Next experiments</h2><p>Compare baseline, repairs and repairs plus requests under identical sampled cases. Evaluate EV-only, PV-only and combined additions; record limiting equipment, remaining margins, delivered service, losses and assumed cost. Joint capacity must be calculated jointly: single-home capacities cannot be added into a street total. These are planned research questions, not completed numerical findings.</p>
<h2>How to reproduce and review</h2><pre>PYTHONPATH=src python scripts/reproduce_research.py
PYTHONPATH=src python scripts/reproduce_project_research.py
PYTHONPATH=src python scripts/build_research_page.py
PYTHONPATH=src python -m pytest -q</pre><p>The page tables and baseline figures are generated from <code>evidence/simbench-baseline-research.json</code> , <code>evidence/matched-project-research.json</code> and <code>evidence/powerfactory-phase4-user-results.md</code>. Automated tests cover reproducibility, numerical references and failure handling. See the included test logs for the executed counts rather than assuming a test count is an accuracy certificate.</p>
<h2>Limits</h2><p>The interoperability scope is balanced, fixed-PQ, 50 Hz snapshots. Solar uses negative PQ loads; no inverter controls, protection, zero-sequence or time-series model is exported. Six snapshots do not represent all SimBench networks. The case named n1 does not disconnect equipment. Cost comparisons cover evaluated candidates and assumed prices. No claim of full VDE/TAB conformity or utility certification is made.</p>'''
    overview = '''<p class="lede">From a connection request to a calculation, a reviewed plan and traceable evidence.</p>
<h2>The problem</h2><p>More charging and rooftop solar change voltage and equipment loading in a neighbourhood. A planner needs to understand the existing grid, the effect of new requests and which tested changes could help.</p>
<h2>The workflow</h2><div class="flow"><span>1 · Select and check the grid</span><span>2 · Repair inherited problems</span><span>3 · Add requests at homes</span><span>4 · Compare joint plans</span><span>5 · Review and export</span></div>
<p>One saved project contains Map, Capacity, Grid data and Evidence views. Changes create versions; History and Undo support review. Studies retain the selected assumptions and effective connection powers. Failed calculations remain unresolved.</p>
<h2>What I am building and learning</h2><p>I am Mohamed Khaled, an electrical-engineering student developing GRIDFORM as an ongoing learning and research project. I use public benchmark networks to investigate connection assessment, scenario sensitivity and reproducible engineering software. AI assists coding and review; the numerical claims must remain linked to executed studies.</p>
<h2>Architecture</h2><p>The browser sends study inputs to a Python/FastAPI service. The assessment engine builds the selected network state and calls pandapower. SQLite stores project versions and research records. Reports, workbooks and DGS exports use those selected inputs and results. Presentation code does not invent electrical values.</p>
<h2>What is demonstrated</h2><p>Saved planning workflows, studies on six packaged SimBench networks, German Excel/PDF reporting and electrical snapshot export. Three small PowerFactory home-voltage comparisons agree within the declared tolerance. Native diagram export is implemented for testing; external acceptance and full-city comparison remain pending.</p>
<h2>Use and scope</h2><p>This is preliminary engineering decision support. It helps expose assumptions and compare evaluated alternatives. It is not a connection permit or a complete regulatory assessment. Read <a href="research-evidence.html">Research &amp; Evidence</a> for findings, limitations and reproduction commands.</p>'''
    return {'research-evidence.html': shell('Research & Evidence', body),
            'project-overview.html': shell('What is GRIDFORM?', overview)}


def build(root=ROOT):
    pages = render(root)
    for folder in (root / 'docs', root / 'src/gridform/web'):
        folder.mkdir(parents=True, exist_ok=True)
        for name, text in pages.items():
            (folder / name).write_text(text, encoding='utf-8')
    return pages


if __name__ == '__main__':
    print('\n'.join(build()))
