"""GET /api/grid-projects/{id}/grid: the project's grid at a step, with that step's repairs applied."""
from fastapi.testclient import TestClient
import pytest
from gridform import engine
from gridform.api import create_app

PASSWORD = 'correct horse battery'
ORIGINAL_STEP = {'n': 0, 'kind': 'original', 'title': 'Original grid', 'note': ''}
REPAIRS = [{'measure': {'kind': 'transformer_size', 'sn_kva': 630}, 'reason': 'grid', 'cost_eur': 28000.0},
           {'measure': {'kind': 'parallel_cable', 'to_bus': 'home_3'}, 'reason': 'grid', 'cost_eur': 9000.0}]


@pytest.fixture
def client(tmp_path):
    client = TestClient(create_app(tmp_path / 'studies.sqlite3'))
    assert client.post('/api/auth/register', json={'username': 'alice', 'password': PASSWORD}).status_code == 201
    return client


def project_with_repairs(client):
    """Version 0: the original grid. Version 1: one repair step with a 630 kVA transformer and a second cable."""
    pid = client.post('/api/grid-projects', json={'name': 'Grid view', 'network_id': 'simbench_rural3_v1', 'assumption': 'default'}).json()['project']['id']
    state = {'network_id': 'simbench_rural3_v1', 'assumption': 'default', 'repairs': REPAIRS, 'requests': [], 'decisions': {},
             'steps': [ORIGINAL_STEP, {'n': 1, 'kind': 'repair', 'title': 'Transformer 630 kVA, second cable', 'note': ''}],
             'finalized': False}
    response = client.post(f'/api/grid-projects/{pid}/versions', json={'base': 0, 'note': 'Repairs', 'state': state})
    assert response.status_code == 201, response.text
    return pid


def test_step_with_repairs_has_the_catalogue_transformer_and_the_parallel_cable(client):
    pid = project_with_repairs(client)
    response = client.get(f'/api/grid-projects/{pid}/grid', params={'version': 1, 'step': 1})
    assert response.status_code == 200, response.text
    grid = response.json()
    unit = engine.catalogue_transformer(630, 20.0, 0.4)
    trafo = grid['transformer']
    assert trafo['sn_kva'] == 630 and trafo['original_sn_kva'] != 630
    assert (trafo['vk_percent'], trafo['vkr_percent'], trafo['pfe_kw']) == (unit['vk_percent'], unit['vkr_percent'], unit['pfe_kw'])
    assert trafo['replaced'] and trafo['catalogue']['id'] == unit['id'] and trafo['catalogue']['source'] == unit['source']
    # the cables from the station to home_3 run twice, every other cable once
    doubled = {l['id'] for l in grid['lines'] if l['parallel'] == 2}
    assert doubled and all(l['parallel'] == 1 for l in grid['lines'] if l['id'] not in doubled)
    last = next(l for l in grid['lines'] if l['to'] == 'home_3' or l['from'] == 'home_3')
    assert last['parallel'] == 2
    assert grid['totals']['parallel_m'] == pytest.approx(sum(l['length_m'] for l in grid['lines'] if l['parallel'] == 2), abs=0.5)
    assert [(r['measure']['kind'], r['cost_eur']) for r in grid['repairs']] == [('transformer_size', 28000.0), ('parallel_cable', 9000.0)]
    assert grid['repairs_cost_eur'] == 37000.0
    assert grid['step'] == {'n': 1, 'kind': 'repair', 'title': 'Transformer 630 kVA, second cable'}
    assert sum(f['homes'] for f in grid['feeders']) == grid['totals']['homes']


def test_original_step_has_no_repairs(client):
    pid = project_with_repairs(client)
    grid = client.get(f'/api/grid-projects/{pid}/grid', params={'version': 1, 'step': 0}).json()
    assert grid['repairs'] == [] and not grid['transformer']['replaced'] and grid['transformer']['catalogue'] is None
    assert grid['transformer']['sn_kva'] == grid['transformer']['original_sn_kva']
    assert all(l['parallel'] == 1 for l in grid['lines'])
    # default: the last step of the newest version
    assert client.get(f'/api/grid-projects/{pid}/grid').json()['transformer']['sn_kva'] == 630


def test_unknown_version_step_and_other_users(client, tmp_path):
    pid = project_with_repairs(client)
    assert client.get(f'/api/grid-projects/{pid}/grid', params={'version': 5}).json()['error']['code'] == 'version_not_found'
    missing = client.get(f'/api/grid-projects/{pid}/grid', params={'version': 1, 'step': 9})
    assert missing.status_code == 404 and missing.json()['error']['code'] == 'step_not_found'
    client.post('/api/auth/logout')
    assert client.get(f'/api/grid-projects/{pid}/grid').status_code == 401
    # another signed-in user does not see the project
    assert client.post('/api/auth/register', json={'username': 'bob', 'password': PASSWORD}).status_code == 201
    other = client.get(f'/api/grid-projects/{pid}/grid')
    assert other.status_code == 404 and other.json()['error']['code'] == 'project_not_found'


def test_middle_step_has_only_the_repairs_up_to_it(client):
    """Version 2: step 1 added the transformer (made by version 1), step 2 the cable; a step's grid is the grid its version made."""
    pid = client.post('/api/grid-projects', json={'name': 'Two steps', 'network_id': 'simbench_rural3_v1', 'assumption': 'default'}).json()['project']['id']
    step1 = {'n': 1, 'kind': 'repair', 'title': 'Transformer 630 kVA', 'note': ''}
    step2 = {'n': 2, 'kind': 'repair', 'title': 'Second cable', 'note': ''}
    base = {'network_id': 'simbench_rural3_v1', 'assumption': 'default', 'requests': [], 'decisions': {}, 'finalized': False}
    for n, repairs, steps in ((0, REPAIRS[:1], [ORIGINAL_STEP, step1]), (1, REPAIRS, [ORIGINAL_STEP, step1, step2])):
        state = {**base, 'repairs': repairs, 'steps': steps}
        assert client.post(f'/api/grid-projects/{pid}/versions', json={'base': n, 'note': 'Repair', 'state': state}).status_code == 201
    one = client.get(f'/api/grid-projects/{pid}/grid', params={'version': 2, 'step': 1}).json()
    assert one['transformer']['sn_kva'] == 630 and one['transformer']['replaced']
    assert all(l['parallel'] == 1 for l in one['lines'])
    assert [r['measure']['kind'] for r in one['repairs']] == ['transformer_size']
    two = client.get(f'/api/grid-projects/{pid}/grid', params={'version': 2, 'step': 2}).json()
    assert two['transformer']['sn_kva'] == 630 and any(l['parallel'] == 2 for l in two['lines'])
    assert [r['measure']['kind'] for r in two['repairs']] == ['transformer_size', 'parallel_cable']
