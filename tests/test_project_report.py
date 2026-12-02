"""The finished project: report PDF, results workbook and the demo projects, all recomputed on the server."""
import io
import json
import sqlite3

from fastapi.testclient import TestClient
from openpyxl import load_workbook
import pdfplumber
import pytest
from pypdf import PdfReader

from gridform import projects
from gridform.api import create_app

PASSWORD = 'correct horse battery'
DEMOS = {'village-today-stress-test': ('Village today · stress test', 'simbench_rural3_v1', 'stress', 8),
         'city-today-checked-reinforcement': ('City today · checked reinforcement', 'simbench_urban6_v1', 'stress', 5),
         'city-today-connection-requests': ('City today · connection requests', 'simbench_urban6_v1', 'stress', 2),
         'city-2034-transformer-study': ('City 2034 · transformer study', 'simbench_urban6_2034_v1', 'stress', 2),
         'village-2034': ('Village 2034', 'simbench_rural3_2034_v1', 'default', 3)}


@pytest.fixture(scope='module')
def app(tmp_path_factory):
    return create_app(tmp_path_factory.mktemp('report') / 'studies.sqlite3')


def signed_up(app, username):
    client = TestClient(app)
    assert client.post('/api/auth/register', json={'username': username, 'password': PASSWORD}).status_code == 201
    return client


@pytest.fixture(scope='module')
def alice(app):
    return signed_up(app, 'alice')


@pytest.fixture(scope='module')
def copies(alice):
    """demo id -> the project id of alice's copy."""
    out = {}
    for demo in DEMOS:
        response = alice.post(f'/api/grid-projects/demos/{demo}')
        assert response.status_code == 201, response.text
        out[demo] = response.json()['project']['id']
    return out


def text(data):
    with pdfplumber.open(io.BytesIO(data)) as doc:
        return ' '.join(' '.join((page.extract_text() or '') for page in doc.pages).split())


def test_demo_files_are_valid_project_files_and_listed(alice, copies):
    files = projects.demo_files()
    assert set(files) == set(DEMOS)
    for demo, (name, network_id, assumption, steps) in DEMOS.items():
        file = projects.ProjectFile.model_validate(files[demo])
        assert (file.project.name, file.project.network_id, file.project.assumption) == (name, network_id, assumption)
        assert len(file.versions[-1].state.steps) == steps
    listed = {d['id']: d for d in alice.get('/api/grid-projects/demos').json()['demos']}
    today, later = listed['village-today-stress-test'], listed['village-2034']
    assert (today['finalized'], today['request_count'], today['total_cost_eur']) == (True, 14, 18300.0)
    assert (later['finalized'], later['request_count'], later['total_cost_eur']) == (False, 0, 53772.0)
    # A copy is the user's own project with every version of the demo.
    copy = alice.get(f'/api/grid-projects/{copies["village-today-stress-test"]}').json()
    assert copy['project']['name'] == 'Village today · stress test' and len(copy['versions']) == 8
    assert copy['state'] == files['village-today-stress-test']['versions'][-1]['state']
    assert alice.post('/api/grid-projects/demos/nothing-here').json()['error']['code'] == 'demo_not_found'


def test_village_today_demo_ends_with_a_final_check_that_holds(alice, copies):
    res = alice.get(f'/api/grid-projects/{copies["village-today-stress-test"]}/results').json()
    start, final, steps = res['start'], res['final'], res['steps']
    assert not start['holds'] and round(start['values']['vmin'], 4) == 0.8986 and round(start['values']['transformer_loading'], 1) == 97.3
    assert [s['kind'] for s in steps] == ['original', 'repair', 'requests', 'repair', 'decision', 'decision', 'decision', 'final']
    tap, requests, trafo = steps[1], steps[2], steps[3]
    assert tap['after']['holds'] and tap['cost_eur'] == 300 and round(tap['after']['values']['vmin'], 4) == 0.9253
    assert not requests['after']['holds'] and requests['after']['new'] > 0 and round(requests['after']['values']['transformer_loading'], 1) == 141.5
    assert trafo['cost_eur'] == 18000 and trafo['before'] == requests['after']
    assert final['requests'] and final['holds'] and final['new'] == 0 and steps[-1]['after'] == steps[-2]['after']
    assert res['finalized'] and res['costs'] == {'grid': 300.0, 'requests': 18000.0, 'total': 18300.0}


def test_report_pdf_in_english_and_german(app, alice, copies):
    project_id = copies['village-2034']
    en = alice.get(f'/api/grid-projects/{project_id}/report.pdf')
    assert en.status_code == 200 and en.headers['content-type'] == 'application/pdf'
    assert en.headers['content-disposition'] == 'attachment; filename="village-2034-v2-report-en.pdf"'
    assert en.content.startswith(b'%PDF') and len(PdfReader(io.BytesIO(en.content)).pages) > 1
    words = text(en.content)
    for key in ('Grid project report', 'Village 2034', 'Village 2034 (simbench_rural3_2034_v1)', 'Default load range', '2 of 2',
                'Costs are planning assumptions, not official prices.', '1 Starting point', '2 The plan, in order',
                '3 Requests and decisions', '4 Final check', '5 Total cost', '6 Assumptions and evidence',
                'Transformer overloaded', '150.1 %', '0.8959 p.u.', 'Added: transformer 630 kVA', 'Added: second cable to Home 73',
                'This project has no requests.', 'the grid holds in every tested case', '18,000 €', '35,772 €', '53,772 €',
                'Grid problems (zero requests)', 'Study hashes', app.version):
        assert key in words, key
    de = alice.get(f'/api/grid-projects/{project_id}/report.pdf?lang=de')
    assert de.status_code == 200 and de.content.startswith(b'%PDF')
    words = text(de.content)
    for key in ('Bericht zum Netzprojekt', 'Dorf 2034', 'Kosten sind Planungsannahmen, keine offiziellen Preise.', '1 Ausgangslage',
                '4 Abschlussprüfung', '6 Annahmen und Nachweise', 'Transformator überlastet', '150,1 %', '0,8959 p.u.', '53.772 €'):
        assert key in words, key
    assert 'Costs are planning assumptions' not in words
    # An older version: only its own steps.
    old = alice.get(f'/api/grid-projects/{project_id}/report.pdf?version=0')
    assert old.status_code == 200 and 'Step 1' not in text(old.content) and '0 of 2' in text(old.content)
    assert alice.get(f'/api/grid-projects/{project_id}/report.pdf?version=3').json()['error']['code'] == 'version_not_found'
    assert alice.get(f'/api/grid-projects/{project_id}/report.pdf?lang=fr').status_code == 422


def test_results_workbook(alice, copies):
    response = alice.get(f'/api/grid-projects/{copies["village-today-stress-test"]}/results.xlsx?lang=en')
    assert response.status_code == 200
    assert response.headers['content-type'] == 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    book = load_workbook(io.BytesIO(response.content))
    assert book.sheetnames == ['Project record', 'Plan', 'Requests', 'Final check', 'Costs', 'Rules references', 'Revision history', 'Research studies']
    plan = list(book['Plan'].values)
    assert plan[0][:4] == ('Step', 'Kind', 'Title', 'What it changed') and len(plan) == 1 + 8
    assert plan[1][4] is None and round(plan[1][5], 4) == 0.8986          # the original grid has no "before"
    assert plan[2][-2] == 300 and plan[2][-3] == 'holds'
    requests = {row[0]: row for row in list(book['Requests'].values)[1:]}
    assert len(requests) == 14 and requests['NA-2611'][4:] == ('dim_14a', '§14a dimming: 4.2 kW', 4.2)
    assert requests['NA-2613'][4:] == ('limit_power', 'Limited: 15.0 kW', 15) and requests['NA-2612'][4] == 'open'
    final = list(book['Final check'].values)
    assert final[0][0] == 'Holds' and final[0][1] == 'New problems: 0'
    costs = {row[0]: row[3] for row in book['Costs'].values if row and row[0]}
    assert costs['Total'] == 18300 and costs['For the requests'] == 18000 and costs['Grid problems (zero requests)'] == 300


def test_other_users_and_signed_out_get_nothing(app, copies):
    bob = signed_up(app, 'bob')
    project_id = copies['village-2034']
    for path in ('report.pdf', 'report.pdf?lang=de', 'results.xlsx', 'results'):
        response = bob.get(f'/api/grid-projects/{project_id}/{path}')
        assert response.status_code == 404 and response.json()['error']['code'] == 'project_not_found'
        assert TestClient(app).get(f'/api/grid-projects/{project_id}/{path}').status_code == 401
    assert TestClient(app).post('/api/grid-projects/demos/village-2034').status_code == 401
    assert bob.post('/api/grid-projects/demos/village-2034', headers={'Origin': 'https://evil.example'}).status_code == 403


def test_a_project_file_round_trips_the_demo(alice, copies):
    exported = alice.get(f'/api/grid-projects/{copies["village-today-stress-test"]}/export').json()
    imported = alice.post('/api/grid-projects/import', content=json.dumps(exported), headers={'Content-Type': 'application/json'})
    assert imported.status_code == 201
    assert imported.json()['state'] == exported['versions'][-1]['state'] and imported.json()['state']['finalized'] is True


FIVE = 'five_house_v1'


def five_house_project(client, steps, versions):
    """A five-house project with these states saved one after another; returns its id."""
    project_id = client.post('/api/grid-projects', json={'name': 'Five houses', 'network_id': FIVE, 'assumption': 'default'}).json()['project']['id']
    for base, extra in enumerate(versions):
        state = {'network_id': FIVE, 'assumption': 'default', 'repairs': [], 'requests': [], 'decisions': {},
                 'steps': steps[:base + 2], 'finalized': False, **extra}
        response = client.post(f'/api/grid-projects/{project_id}/versions', json={'base': base, 'note': f'Step {base + 1}', 'state': state})
        assert response.status_code == 201, response.text
    return project_id


ORIGINAL = {'n': 0, 'kind': 'original', 'title': 'Original grid', 'note': ''}


def test_workbook_keeps_titles_and_ids_that_look_like_formulas_as_text(app):
    client = signed_up(app, 'mallory')
    formula = '=HYPERLINK("https://evil.example","Click")'
    steps = [ORIGINAL, {'n': 1, 'kind': 'requests', 'title': formula, 'note': ''}]
    project_id = five_house_project(client, steps, [{'requests': [{'id': '=1+1', 'kind': 'ev', 'bus_id': 'house_1', 'p_kw': 3.7}]}])
    response = client.get(f'/api/grid-projects/{project_id}/results.xlsx?lang=en')
    assert response.status_code == 200
    book = load_workbook(io.BytesIO(response.content))
    title, rid = book['Plan']['C3'], book['Requests']['A2']
    assert (title.value, title.data_type) == (formula, 's') and (rid.value, rid.data_type) == ('=1+1', 's')
    assert not [c.coordinate for ws in book.worksheets for row in ws.iter_rows() for c in row if c.data_type == 'f']


def test_workbook_drops_control_characters_saved_before_they_were_refused(app):
    client = signed_up(app, 'oldtimer')
    steps = [ORIGINAL, {'n': 1, 'kind': 'requests', 'title': 'Requests', 'note': ''}]
    project_id = five_house_project(client, steps, [{'requests': [{'id': 'r1', 'kind': 'ev', 'bus_id': 'house_1', 'p_kw': 3.7}]}])
    with sqlite3.connect(app.state.store.path) as db:
        (state_json,) = db.execute('SELECT state_json FROM grid_project_versions WHERE project_id=? AND n=1', (project_id,)).fetchone()
        db.execute('UPDATE grid_project_versions SET state_json=? WHERE project_id=? AND n=1',
                   (state_json.replace('"title":"Requests"', '"title":"Req\\u0007uests"'), project_id))
    response = client.get(f'/api/grid-projects/{project_id}/results.xlsx?lang=en')
    assert response.status_code == 200
    assert load_workbook(io.BytesIO(response.content))['Plan']['C3'].value == 'Requests'


def test_step_costs_add_up_to_the_total_when_a_transformer_is_replaced(app):
    """A repair counts with its saved cost at the last step that added it; the transformer a larger one replaced is
    shown at its step as replaced, outside the total."""
    client = signed_up(app, 'planner')
    trafo = lambda kva, cost: {'measure': {'kind': 'transformer_size', 'sn_kva': kva}, 'reason': 'grid', 'cost_eur': cost}
    steps = [ORIGINAL, {'n': 1, 'kind': 'repair', 'title': '400 kVA', 'note': ''}, {'n': 2, 'kind': 'repair', 'title': '630 kVA', 'note': ''}]
    project_id = five_house_project(client, steps, [{'repairs': [trafo(400, 10000.0)]}, {'repairs': [trafo(630, 15000.0)]}])
    results = client.get(f'/api/grid-projects/{project_id}/results').json()
    assert [(s['cost_eur'], s['replaced_cost_eur']) for s in results['steps']] == [(0, 0), (0, 10000.0), (15000.0, 0)]
    assert results['costs']['total'] == 15000.0 == sum(s['cost_eur'] for s in results['steps'])
    plan = list(load_workbook(io.BytesIO(client.get(f'/api/grid-projects/{project_id}/results.xlsx?lang=en').content))['Plan'].values)
    assert plan[2][-2] == 0 and 'Replaced or removed later, not in the total: transformer 400 kVA' in plan[2][3]
    assert plan[3][-2] == 15000
    pdf = text(client.get(f'/api/grid-projects/{project_id}/report.pdf').content)
    assert 'Replaced or removed later, not in the total: transformer 400 kVA' in pdf


def test_german_planning_workbook(alice, copies):
    response = alice.get(f'/api/grid-projects/{copies["village-today-stress-test"]}/results.xlsx')
    assert response.status_code == 200
    book = load_workbook(io.BytesIO(response.content))
    assert book.sheetnames == ['Projektblatt', 'Netzplanung', 'Anschlussanfragen', 'Abschlussprüfung', 'Kosten', 'Regelwerksbezug', 'Änderungsverlauf', 'Kapazitätsstudien']
    assert book['Projektblatt']['A1'].value == 'Projekt'
    assert book['Netzplanung']['A1'].value == 'Schritt'
    assert book['Anschlussanfragen']['D1'].value == 'Beantragt [kW]'
    assert book['Abschlussprüfung'].freeze_panes == 'A4'
    assert book['Regelwerksbezug']['B2'].value == '2026-04'
    for sheet in book:
        assert sheet.auto_filter.ref
        assert sheet.print_area
        assert sheet.print_title_rows
        assert sheet.page_setup.fitToWidth == 1
    assert book['Netzplanung']['F2'].data_type == 'n'
