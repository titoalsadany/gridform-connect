"""Saved grid projects: versions are immutable, every change appends one, and only the owner sees a project."""
import json
import sqlite3
import threading
from fastapi.testclient import TestClient
import pytest
from gridform import projects
from gridform.api import create_app

PASSWORD = 'correct horse battery'
NEW = {'name': 'Village feeder', 'network_id': 'simbench_rural3_v1', 'assumption': 'stress'}
ORIGINAL_STEP = {'n': 0, 'kind': 'original', 'title': 'Original grid', 'note': ''}


@pytest.fixture
def app(tmp_path):
    return create_app(tmp_path / 'studies.sqlite3')


def signed_up(app, username='alice'):
    client = TestClient(app)
    assert client.post('/api/auth/register', json={'username': username, 'password': PASSWORD}).status_code == 201
    return client


def created(client, **changes):
    response = client.post('/api/grid-projects', json={**NEW, **changes})
    assert response.status_code == 201, response.text
    return response.json()


def state(**changes):
    """A state one step after version 0: a grid repair and two requests, one of them decided."""
    return {'network_id': 'simbench_rural3_v1', 'assumption': 'stress',
            'repairs': [{'measure': {'kind': 'tap_step', 'steps': 1}, 'reason': 'grid', 'cost_eur': 1500.0}],
            'requests': [{'id': 'r1', 'kind': 'ev', 'bus_id': 'home_3', 'p_kw': 11},
                         {'id': 'r2', 'kind': 'pv', 'bus_id': 'home_7', 'p_kw': 8, 'q_kvar': 0}],
            'decisions': {'r1': {'key': 'limit_power', 'kw': 7.4}},
            'steps': [ORIGINAL_STEP, {'n': 1, 'kind': 'repair', 'title': 'Tap +1 step', 'note': 'Fixes low voltage on feeder 1'}],
            'finalized': False, **changes}


def canonical(data):
    return projects.ProjectState.model_validate(data).model_dump(mode='json')


def save(client, project_id, base, data=None, note='Starting grid: tap +1 step'):
    return client.post(f'/api/grid-projects/{project_id}/versions', json={'base': base, 'note': note, 'state': data or state()})


def test_create_makes_version_zero(app):
    client = signed_up(app)
    detail = created(client, name='  Village feeder  ')
    project = detail['project']
    assert (project['name'], project['network_id'], project['assumption'], project['version']) == ('Village feeder', 'simbench_rural3_v1', 'stress', 0)
    assert detail['state'] == {'network_id': 'simbench_rural3_v1', 'assumption': 'stress', 'repairs': [], 'requests': [],
                               'decisions': {}, 'steps': [ORIGINAL_STEP], 'finalized': False}
    assert [v['n'] for v in detail['versions']] == [0]
    assert client.get(f'/api/grid-projects/{project["id"]}').json() == detail
    assert client.get('/api/grid-projects').json() == {'projects': [
        {'id': project['id'], 'name': 'Village feeder', 'network_id': 'simbench_rural3_v1', 'assumption': 'stress',
         'version': 0, 'updated_at': project['updated_at'], 'request_count': 0, 'total_cost_eur': 0.0}]}


def test_saving_appends_a_version_and_keeps_the_old_one(app):
    client = signed_up(app)
    first = created(client)
    project_id = first['project']['id']
    saved = save(client, project_id, 0)
    assert saved.status_code == 201
    detail = saved.json()
    assert detail['project']['version'] == 1 and detail['state'] == canonical(state())
    assert [(v['n'], v['note']) for v in detail['versions']] == [(0, 'Project created'), (1, 'Starting grid: tap +1 step')]
    assert client.get(f'/api/grid-projects/{project_id}/versions/0').json()['state'] == first['state']
    one = client.get(f'/api/grid-projects/{project_id}/versions/1').json()
    assert (one['n'], one['note'], one['state']) == (1, 'Starting grid: tap +1 step', canonical(state()))
    assert client.get(f'/api/grid-projects/{project_id}/versions/2').json()['error']['code'] == 'version_not_found'
    listed = client.get('/api/grid-projects').json()['projects'][0]
    assert (listed['version'], listed['request_count'], listed['total_cost_eur']) == (1, 2, 1500.0)
    # A repair without a cost makes the total unknown. (The network and assumption stay: see test_a_project_keeps_its_network.)
    unknown = state(repairs=[*state()['repairs'], {'measure': {'kind': 'transformer_size', 'sn_kva': 630},
                                                   'reason': 'requests', 'cost_eur': None}])
    assert save(client, project_id, 1, unknown).status_code == 201
    listed = client.get('/api/grid-projects').json()['projects'][0]
    assert (listed['version'], listed['assumption'], listed['total_cost_eur']) == (2, 'stress', None)


def test_a_repair_names_the_request_it_serves(app):
    client = signed_up(app)
    project_id = created(client)['project']['id']
    cable = {'measure': {'kind': 'parallel_cable', 'to_bus': 'home_3'}, 'reason': 'requests', 'cost_eur': 9000.0, 'for_request': 'r1'}
    saved = save(client, project_id, 0, state(repairs=[*state()['repairs'], cable]))
    assert saved.status_code == 201, saved.text
    repairs = saved.json()['state']['repairs']
    assert [r['for_request'] for r in repairs] == [None, 'r1']   # optional: a repair without it is the grid's
    assert save(client, project_id, 1, state(repairs=[{**cable, 'for_request': 'x' * 41}])).status_code == 422


def test_save_from_a_stale_version_is_refused(app):
    client = signed_up(app)
    project_id = created(client)['project']['id']
    assert save(client, project_id, 0).status_code == 201
    stale = save(client, project_id, 0, state(finalized=True), note='From another tab')
    assert stale.status_code == 409
    assert stale.json()['error']['code'] == 'stale_version' and stale.json()['error']['current'] == 1
    detail = client.get(f'/api/grid-projects/{project_id}').json()
    assert detail['project']['version'] == 1 and detail['state']['finalized'] is False


def test_parallel_saves_from_one_base_append_one_version(app):
    client = signed_up(app)
    project_id = created(client)['project']['id']
    cookies = dict(client.cookies)
    barrier, codes = threading.Barrier(6), []

    def one(i):
        worker = TestClient(app, cookies=cookies)
        barrier.wait()
        codes.append(save(worker, project_id, 0, note=f'tab {i}').status_code)

    threads = [threading.Thread(target=one, args=(i,)) for i in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(codes) == [201] + [409] * 5
    assert [v['n'] for v in client.get(f'/api/grid-projects/{project_id}').json()['versions']] == [0, 1]


def test_restore_copies_an_old_version_as_the_newest(app):
    client = signed_up(app)
    first = created(client)
    project_id = first['project']['id']
    save(client, project_id, 0)
    restored = client.post(f'/api/grid-projects/{project_id}/restore/0')
    assert restored.status_code == 201
    detail = restored.json()
    assert detail['project']['version'] == 2 and detail['state'] == first['state']
    assert [(v['n'], v['note']) for v in detail['versions']] == [
        (0, 'Project created'), (1, 'Starting grid: tap +1 step'), (2, 'Restored version 0')]
    assert client.get(f'/api/grid-projects/{project_id}/versions/1').json()['state'] == canonical(state())
    missing = client.post(f'/api/grid-projects/{project_id}/restore/7')
    assert missing.status_code == 404 and missing.json()['error']['code'] == 'version_not_found'


def test_export_then_import_gives_the_same_versions(app):
    alice, bob = signed_up(app, 'alice'), signed_up(app, 'bob')
    project_id = created(alice, name='Dörfli Süd / feeder 1')['project']['id']
    save(alice, project_id, 0)
    alice.post(f'/api/grid-projects/{project_id}/restore/0')
    exported = alice.get(f'/api/grid-projects/{project_id}/export')
    assert exported.status_code == 200
    assert exported.headers['content-disposition'] == 'attachment; filename="dorfli-sud-feeder-1.gridform.json"'
    file = exported.json()
    assert (file['format'], file['version'], file['app_version']) == ('gridform-project', 1, app.version)
    assert file['project'] == {'name': 'Dörfli Süd / feeder 1', 'network_id': 'simbench_rural3_v1', 'assumption': 'stress'}
    assert [v['n'] for v in file['versions']] == [0, 1, 2]
    imported = bob.post('/api/grid-projects/import', json=file)
    assert imported.status_code == 201
    copy_id = imported.json()['project']['id']
    assert copy_id != project_id and imported.json()['project']['version'] == 2
    assert bob.get(f'/api/grid-projects/{copy_id}/export').json() == file
    assert [p['id'] for p in alice.get('/api/grid-projects').json()['projects']] == [project_id]


def test_import_refuses_files_that_are_not_valid_projects(app):
    client = signed_up(app)
    project_id = created(client)['project']['id']
    save(client, project_id, 0)
    file = client.get(f'/api/grid-projects/{project_id}/export').json()
    first, second = file['versions']
    broken_state = {**second, 'state': {**second['state'], 'decisions': {'nobody': {'key': 'reject', 'kw': None}}}}
    for bad in ({**file, 'format': 'gridform-study'}, {**file, 'version': 2}, {**file, 'versions': []},
                {**file, 'versions': [first, broken_state]}, {**file, 'versions': [second]},
                {**file, 'versions': [first, {**second, 'created_at': 'yesterday'}]},
                {**file, 'project': {**file['project'], 'assumption': 'default'}}, {**file, 'extra': 1}):
        response = client.post('/api/grid-projects/import', json=bad)
        assert response.status_code == 422 and response.json()['error']['code'] == 'invalid_input'
    assert len(client.get('/api/grid-projects').json()['projects']) == 1


def test_invalid_states_are_rejected(app):
    client = signed_up(app)
    project_id = created(client)['project']['id']
    twice = state()['requests'][0]
    bad_states = [state(decisions={'r9': {'key': 'reject', 'kw': None}}), state(network_id='simbench_mars_v1'),
                  state(requests=[twice, twice], decisions={}), state(assumption='worst'),
                  state(repairs=[{'measure': {'kind': 'tap_step', 'steps': 0}, 'reason': 'grid', 'cost_eur': 1}]),
                  state(decisions={'r1': {'key': 'as_requested', 'kw': None}}), state(steps=[{**ORIGINAL_STEP, 'title': 'x' * 121}]),
                  state(requests=[{**twice, 'id': 'x' * 41}], decisions={}), state(unexpected=True)]
    for bad in bad_states:
        response = save(client, project_id, 0, bad)
        assert response.status_code == 422 and response.json()['error']['code'] == 'invalid_input', bad
    for note in ('', 'two\nlines', 'x' * 201):
        assert save(client, project_id, 0, note=note).status_code == 422
    for body in ({**NEW, 'network_id': 'simbench_mars_v1'}, {**NEW, 'assumption': 'worst'}, {**NEW, 'name': ' '}):
        assert client.post('/api/grid-projects', json=body).status_code == 422
    assert client.get(f'/api/grid-projects/{project_id}').json()['project']['version'] == 0


def test_other_users_get_not_found(app):
    alice, bob = signed_up(app, 'alice'), signed_up(app, 'bob')
    project_id = created(alice)['project']['id']
    base = f'/api/grid-projects/{project_id}'
    for response in (bob.get(base), bob.get(f'{base}/versions/0'), save(bob, project_id, 0),
                     bob.post(f'{base}/restore/0'), bob.get(f'{base}/export'), bob.delete(base)):
        assert response.status_code == 404 and response.json()['error']['code'] == 'project_not_found'
    assert bob.get('/api/grid-projects').json() == {'projects': []}
    assert alice.get(base).json()['project']['version'] == 0


def test_delete_removes_the_project_and_its_versions(app):
    client = signed_up(app)
    project_id = created(client)['project']['id']
    save(client, project_id, 0)
    assert client.delete(f'/api/grid-projects/{project_id}').status_code == 204
    assert client.get(f'/api/grid-projects/{project_id}').status_code == 404
    assert client.delete(f'/api/grid-projects/{project_id}').status_code == 404
    with sqlite3.connect(app.state.store.path) as db:
        assert db.execute('SELECT COUNT(*) FROM grid_project_versions').fetchone()[0] == 0


def test_project_version_and_size_caps(app, monkeypatch):
    client = signed_up(app)
    monkeypatch.setattr(projects, 'MAX_PROJECTS', 2)
    monkeypatch.setattr(projects, 'MAX_VERSIONS', 3)
    project_id = created(client)['project']['id']
    file = client.get(f'/api/grid-projects/{project_id}/export').json()
    created(client)
    full = client.post('/api/grid-projects', json=NEW)
    assert full.status_code == 422 and full.json()['error']['code'] == 'too_many_projects'
    assert client.post('/api/grid-projects/import', json=file).json()['error']['code'] == 'too_many_projects'
    assert save(client, project_id, 0).status_code == 201
    assert client.post(f'/api/grid-projects/{project_id}/restore/0').status_code == 201
    for response in (save(client, project_id, 2), client.post(f'/api/grid-projects/{project_id}/restore/0')):
        assert response.status_code == 422 and response.json()['error']['code'] == 'too_many_versions'
    client.delete(f'/api/grid-projects/{project_id}')
    long_file = {**file, 'versions': [{**file['versions'][0], 'n': n} for n in range(4)]}
    assert client.post('/api/grid-projects/import', json=long_file).json()['error']['code'] == 'too_many_versions'
    # A state just over 1 MB reaches the handler (the body cap is above it) and is refused there with a clear code.
    other_id = client.get('/api/grid-projects').json()['projects'][0]['id']
    many = [{'id': f'request-{i:06d}', 'kind': 'ev', 'bus_id': 'home_3', 'p_kw': 11.0, 'q_kvar': 0.0} for i in range(13_000)]
    big = state(requests=many, decisions={})
    body = json.dumps({'base': 0, 'note': 'Many requests', 'state': big}, separators=(',', ':'))
    assert projects.MAX_STATE_BYTES < len(json.dumps(canonical(big), separators=(',', ':'))) and len(body) < projects.BODY_BYTES
    oversize = client.post(f'/api/grid-projects/{other_id}/versions', content=body, headers={'Content-Type': 'application/json'})
    assert oversize.status_code == 422 and oversize.json()['error']['code'] == 'state_too_large'


def test_projects_need_an_account_and_a_same_site_origin(app):
    signed_out = TestClient(app)
    for response in (signed_out.get('/api/grid-projects'), signed_out.post('/api/grid-projects', json=NEW),
                     signed_out.get('/api/grid-projects/any'), signed_out.post('/api/grid-projects/import', json={}),
                     signed_out.post('/api/grid-projects/any/restore/0'), signed_out.delete('/api/grid-projects/any')):
        assert response.status_code == 401 and response.json()['error']['code'] == 'sign_in_required'
    client = signed_up(app)
    project_id = created(client)['project']['id']
    other_site = {'Origin': 'https://evil.example'}
    for response in (client.post('/api/grid-projects', json=NEW, headers=other_site),
                     client.post(f'/api/grid-projects/{project_id}/versions', json={'base': 0, 'note': 'x', 'state': state()}, headers=other_site),
                     client.post(f'/api/grid-projects/{project_id}/restore/0', headers=other_site),
                     client.delete(f'/api/grid-projects/{project_id}', headers=other_site)):
        assert response.status_code == 403 and response.json()['error']['code'] == 'cross_site'
    assert client.get(f'/api/grid-projects/{project_id}').json()['project']['version'] == 0


def test_rename_changes_only_the_name(app):
    alice, bob = signed_up(app, 'alice'), signed_up(app, 'bob')
    detail = created(alice)
    project_id = detail['project']['id']
    renamed = alice.patch(f'/api/grid-projects/{project_id}', json={'name': '  Feeder 1 study  '})
    assert renamed.status_code == 200
    body = renamed.json()
    assert body['project']['name'] == 'Feeder 1 study' and body['project']['version'] == 0 and body['state'] == detail['state']
    assert alice.get('/api/grid-projects').json()['projects'][0]['name'] == 'Feeder 1 study'
    for bad in ({'name': ' '}, {'name': 'x' * 81}, {'name': 'two\nlines'}, {}, {'name': 'ok', 'extra': 1}):
        response = alice.patch(f'/api/grid-projects/{project_id}', json=bad)
        assert response.status_code == 422 and response.json()['error']['code'] == 'invalid_input', bad
    response = bob.patch(f'/api/grid-projects/{project_id}', json={'name': 'Mine now'})
    assert response.status_code == 404 and response.json()['error']['code'] == 'project_not_found'
    assert alice.patch(f'/api/grid-projects/{project_id}', json={'name': 'x'}, headers={'Origin': 'https://evil.example'}).status_code == 403
    assert TestClient(app).patch(f'/api/grid-projects/{project_id}', json={'name': 'x'}).status_code == 401
    assert alice.get(f'/api/grid-projects/{project_id}').json()['project']['name'] == 'Feeder 1 study'


def repair(measure, cost=1000.0):
    return {'measure': measure, 'reason': 'grid', 'cost_eur': cost}


def cable(bus):
    return repair({'kind': 'parallel_cable', 'to_bus': bus})


def test_a_project_with_five_repairs_checks_its_requests_on_all_of_them(app):
    """The request routes take as many grid measures as a project holds (health.MAX_REPAIRS), not 3 or 4."""
    client = signed_up(app)
    project_id = created(client)['project']['id']
    repairs = [repair({'kind': 'transformer_size', 'sn_kva': 630})] + [cable(f'home_{i}') for i in (2, 4, 6, 8)]
    saved = save(client, project_id, 0, state(repairs=repairs))
    assert saved.status_code == 201, saved.text
    applied = [r['measure'] for r in saved.json()['state']['repairs']]
    assert len(applied) == 5
    response = client.post('/api/batch?filename=requests.csv&network=simbench_rural3_v1&assumption=stress&applied=' + json.dumps(applied),
                           content=b'id,kind,bus,p_kw\nNA-1,ev,3,3.7\n')
    assert response.status_code == 200, response.text
    assert response.json()['variants']['NA-1']['measures'] == [{'steps': 0, 'to_bus': None, **m} for m in applied]
    body = {'network_id': 'simbench_rural3_v1', 'assumption': 'stress', 'applied': applied,
            'request': {'kind': 'ev', 'bus_id': 'home_3', 'p_kw': 3.7}}
    for route in ('/api/fixes', '/api/reinforce'):
        assert client.post(route, json=body).status_code == 200, route


def test_states_the_engine_cannot_calculate_are_refused(app):
    """The rules health.py checks a state by, so a saved or imported state never makes health, check or report 422."""
    client = signed_up(app)
    project_id = created(client)['project']['id']
    tap = repair({'kind': 'tap_step', 'steps': 1})
    trafo = lambda kva: repair({'kind': 'transformer_size', 'sn_kva': kva})
    bad_states = [state(repairs=[tap, tap]), state(repairs=[trafo(400), trafo(630)]),
                  state(repairs=[cable(f'home_{i}') for i in range(1, 10)]),
                  state(decisions={'r1': {'key': 'limit_power', 'kw': None}}), state(decisions={'r1': {'key': 'limit_power', 'kw': 12}}),
                  state(decisions={'r1': {'key': 'limit_power', 'kw': 0}}), state(decisions={'r2': {'key': 'dim_14a', 'kw': None}}),
                  state(repairs=[cable('home_999')]),
                  state(repairs=[repair({'kind': 'parallel_cable', 'to_bus': 'home_3', 'from_bus': 'home_90'})]),
                  state(requests=[{'id': 'r1', 'kind': 'ev', 'bus_id': 'home_999', 'p_kw': 11}], decisions={})]
    for bad in bad_states:
        response = save(client, project_id, 0, bad)
        assert response.status_code == 422 and response.json()['error']['code'] == 'invalid_input', bad
    good = state(repairs=[trafo(630), *[cable(f'home_{i}') for i in range(1, 8)]], decisions={'r1': {'key': 'dim_14a', 'kw': None}})
    assert save(client, project_id, 0, good).status_code == 201
    # The same models validate an import: a hand-edited file with two tap steps is refused too.
    file = client.get(f'/api/grid-projects/{project_id}/export').json()
    file['versions'][-1]['state']['repairs'] = [tap, tap]
    assert client.post('/api/grid-projects/import', json=file).json()['error']['code'] == 'invalid_input'


def test_a_project_keeps_its_network_and_assumption(app):
    client = signed_up(app)
    project_id = created(client)['project']['id']
    for other in (state(assumption='default'), state(network_id='simbench_rural3_2034_v1')):
        response = save(client, project_id, 0, other)
        assert response.status_code == 422 and response.json()['error']['code'] == 'network_fixed'
    file = client.get(f'/api/grid-projects/{project_id}/export').json()
    first = file['versions'][0]
    mixed = {**file, 'versions': [{**first, 'state': {**first['state'], 'assumption': 'default'}}, {**first, 'n': 1}]}
    assert client.post('/api/grid-projects/import', json=mixed).json()['error']['code'] == 'invalid_input'
    assert client.get(f'/api/grid-projects/{project_id}').json()['project']['version'] == 0


def test_a_finalized_version_takes_only_a_reopen(app):
    client = signed_up(app)
    project_id = created(client)['project']['id']
    final_step = {'n': 2, 'kind': 'final', 'title': 'Finalized', 'note': ''}
    # Finalizing needs a solved final check: tap -1 step holds with both requests (tap +1 does not).
    solved = [{'measure': {'kind': 'tap_step', 'steps': -1}, 'reason': 'grid', 'cost_eur': 1500.0}]
    finalized = state(finalized=True, repairs=solved, steps=[*state()['steps'], final_step])
    assert save(client, project_id, 0, finalized).status_code == 201
    for not_a_reopen in (state(repairs=[]), state(finalized=True, steps=finalized['steps']), state(steps=[ORIGINAL_STEP]),
                         {**finalized, 'finalized': False}):
        response = save(client, project_id, 1, not_a_reopen)
        assert response.status_code == 409 and response.json()['error']['code'] == 'finalized', not_a_reopen
    # As gf-project.js reopen saves it: the same state, not finalized, without the Final step.
    reopened = save(client, project_id, 1, {**finalized, 'finalized': False, 'steps': finalized['steps'][:-1]}, note='Reopened')
    assert reopened.status_code == 201 and reopened.json()['project']['version'] == 2
    assert save(client, project_id, 2, state(repairs=[])).status_code == 201
    # Undo and "Continue from this version" restore a version, finalized or not.
    assert client.post(f'/api/grid-projects/{project_id}/restore/1').status_code == 201
    assert client.post(f'/api/grid-projects/{project_id}/restore/0').status_code == 201


def test_names_titles_notes_and_ids_refuse_control_characters(app):
    client = signed_up(app)
    project_id = created(client)['project']['id']
    request = state()['requests'][1]
    for bad in (state(steps=[ORIGINAL_STEP, {**state()['steps'][1], 'title': 'Tap \x07 step'}]),
                state(steps=[ORIGINAL_STEP, {**state()['steps'][1], 'note': 'tab\there'}]),
                state(requests=[{**request, 'id': 'r\x1b2'}], decisions={})):
        response = save(client, project_id, 0, bad)
        assert response.status_code == 422 and response.json()['error']['code'] == 'invalid_input', bad
    assert save(client, project_id, 0, note='bell \x07').status_code == 422
    assert client.post('/api/grid-projects', json={**NEW, 'name': 'Feeder\x00 1'}).status_code == 422
    assert client.patch(f'/api/grid-projects/{project_id}', json={'name': 'Feeder\x9b1'}).status_code == 422
    multi_line = state(steps=[ORIGINAL_STEP, {**state()['steps'][1], 'note': 'two\nlines'}])
    assert save(client, project_id, 0, multi_line).status_code == 201


def test_version_numbers_beyond_any_project_are_not_a_server_error(app):
    client = signed_up(app)
    project_id = created(client)['project']['id']
    for response in (client.get(f'/api/grid-projects/{project_id}/versions/{2 ** 64}'),
                     client.post(f'/api/grid-projects/{project_id}/restore/{2 ** 64}'),
                     client.get(f'/api/grid-projects/{project_id}/versions/-1')):
        assert response.status_code in (404, 422), response.text


def test_import_and_saves_allow_the_same_number_of_versions(app, monkeypatch):
    """At most MAX_VERSIONS versions (0 .. MAX_VERSIONS - 1), whether imported or saved one by one."""
    client = signed_up(app)
    file = client.get(f'/api/grid-projects/{created(client)["project"]["id"]}/export').json()
    over = {**file, 'versions': [{**file['versions'][0], 'n': n} for n in range(projects.MAX_VERSIONS + 1)]}
    assert client.post('/api/grid-projects/import', json=over).json()['error']['code'] == 'invalid_input'
    monkeypatch.setattr(projects, 'MAX_VERSIONS', 3)
    full = client.post('/api/grid-projects/import', json={**file, 'versions': [{**file['versions'][0], 'n': n} for n in range(3)]})
    assert full.status_code == 201 and full.json()['project']['version'] == 2
    refused = save(client, full.json()['project']['id'], 2)
    assert refused.status_code == 422 and refused.json()['error']['code'] == 'too_many_versions'
    project_id = created(client)['project']['id']
    assert save(client, project_id, 0).status_code == 201
    assert save(client, project_id, 1, note='Third').status_code == 201
    assert save(client, project_id, 2, note='Fourth').json()['error']['code'] == 'too_many_versions'


def test_restore_from_stale_tab_keeps_newer_work(app):
    client = signed_up(app)
    project_id = created(client)['project']['id']
    url = f'/api/grid-projects/{project_id}'
    assert save(client, project_id, 0).status_code == 201
    stale = client.post(f'{url}/restore/0?base=0')
    assert stale.status_code == 409
    assert client.get(url).json()['state'] == canonical(state())
    restored = client.post(f'{url}/restore/0?base=1').json()
    assert restored['project']['version'] == 2
    assert restored['state']['requests'] == []
    assert client.get(f'{url}/versions/1').json()['state'] == canonical(state())
