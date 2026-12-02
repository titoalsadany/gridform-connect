"""A calculation that did not finish is never a pass (acceptance A3), finalizing needs a solved final check, and every
problem of the joint check names the requests it comes from (caused_by)."""
from collections import OrderedDict

from fastapi.testclient import TestClient
import pandapower
from pandapower.powerflow import LoadflowNotConverged
import pytest

from gridform import engine, health, project_report
from gridform.api import create_app

FIVE = 'five_house_v1'
VILLAGE = 'simbench_rural3_v1'
ORIGINAL_STEP = {'n': 0, 'kind': 'original', 'title': 'Original grid', 'note': ''}
FINAL_STEP = {'n': 1, 'kind': 'final', 'title': 'Finalized', 'note': ''}
# 200 kW at the far end of the five-house feeder is more than it can carry: the load flow does not converge.
ABSURD = {'id': 'huge', 'kind': 'ev', 'bus_id': 'house_5', 'p_kw': 200}
FAR = {'id': 'far', 'kind': 'ev', 'bus_id': 'house_5', 'p_kw': 80}
NEAR = {'id': 'near', 'kind': 'ev', 'bus_id': 'house_1', 'p_kw': 11}
SMALL = {'id': 'small', 'kind': 'ev', 'bus_id': 'house_1', 'p_kw': 3.7}


@pytest.fixture
def fresh(monkeypatch):
    """Empty study caches, so no study solved by another test (or before a monkeypatch) is reused."""
    monkeypatch.setattr(health, '_CACHE', OrderedDict())
    monkeypatch.setattr(engine, '_BASELINES', OrderedDict())


@pytest.fixture
def diverging(fresh, monkeypatch):
    def runpp(net, **kwargs):
        raise LoadflowNotConverged('Power Flow nr did not converge after 10 iterations!')
    monkeypatch.setattr(pandapower, 'runpp', runpp)


def assert_unresolved(out, holds_key):
    assert out[holds_key] is False and out['unresolved'] is True
    assert out['reason'].startswith('The load flow did not converge in case "')
    assert [p['kind'] for p in out['problems']] == ['calculation_failed']
    assert out['reason'] in out['problems'][0]['text']


def test_a_load_flow_that_does_not_converge_is_unresolved_never_a_pass(diverging):
    check = health.grid_check(FIVE, 'default', [], [SMALL])
    assert_unresolved(check, 'holds_new')
    assert check['summary']['holds'] is False and check['summary']['unresolved'] is True
    assert all(c['holds'] is None for c in check['summary']['cases'])
    assert check['problems'][0]['caused_by'] == [] and check['cases'] == {}

    zero = health.zero_check(FIVE, 'default', [])
    assert zero['baseline']['holds'] is False and zero['unresolved'] is True and zero['reason'] == zero['baseline']['reason']
    assert zero['problems'][0]['kind'] == 'calculation_failed' and zero['reason'] in zero['problems'][0]['text']

    grid = health.grid_health(FIVE, 'default', [])
    assert grid['baseline']['holds'] is False and grid['unresolved'] is True and grid['options'] == []

    state = {'network_id': FIVE, 'assumption': 'default', 'repairs': [], 'requests': [SMALL], 'decisions': {}}
    final = project_report._outcome(state, {})
    assert final['holds'] is False and final['unresolved'] is True and final['reason'] == check['reason']
    start = project_report._outcome({**state, 'requests': []}, {})
    assert start['holds'] is False and start['unresolved'] is True


def test_an_absurd_load_is_unresolved_with_the_case_named(fresh):
    check = health.grid_check(FIVE, 'default', [], [ABSURD])
    assert_unresolved(check, 'holds_new')
    assert '% load' in check['reason']
    # The grid without the request still solves, so the check of the grid alone is resolved.
    assert health.zero_check(FIVE, 'default', [])['unresolved'] is False


def test_a_preflight_refusal_is_unresolved_with_its_reason(fresh, monkeypatch):
    def refuse(net):
        raise ValueError('Disconnected/unsupplied buses')
    monkeypatch.setattr(engine, 'preflight', refuse)
    check = health.grid_check(FIVE, 'default', [], [SMALL])
    assert check['holds_new'] is False and check['unresolved'] is True
    assert check['reason'].startswith('The calculation failed in case "') and check['reason'].endswith('Disconnected/unsupplied buses')


@pytest.fixture
def client(tmp_path):
    client = TestClient(create_app(tmp_path / 'studies.sqlite3'))
    assert client.post('/api/auth/register', json={'username': 'alice', 'password': 'correct horse battery'}).status_code == 201
    return client


def finalize(client, requests):
    project_id = client.post('/api/grid-projects', json={'name': 'Street', 'network_id': FIVE, 'assumption': 'default'}).json()['project']['id']
    state = {'network_id': FIVE, 'assumption': 'default', 'repairs': [], 'requests': requests, 'decisions': {},
             'steps': [ORIGINAL_STEP, FINAL_STEP], 'finalized': True}
    response = client.post(f'/api/grid-projects/{project_id}/versions', json={'base': 0, 'note': 'Finalized', 'state': state})
    return response, client.get(f'/api/grid-projects/{project_id}').json()


def test_finalizing_an_unresolved_check_is_refused(fresh, client):
    response, project = finalize(client, [ABSURD])
    assert response.status_code == 409
    error = response.json()['error']
    assert error['code'] == 'not_solved' and error['unresolved'] is True
    assert 'did not finish' in error['message'] and error['reason'] in error['message']
    assert project['project']['version'] == 0 and project['state']['finalized'] is False


def test_finalizing_with_new_problems_is_refused_and_a_solved_check_finalizes(fresh, client):
    response, project = finalize(client, [FAR])
    assert response.status_code == 409
    error = response.json()['error']
    assert error['code'] == 'not_solved' and error['unresolved'] is False and 'new or worse problems' in error['message']
    assert project['project']['version'] == 0
    response, project = finalize(client, [SMALL])
    assert response.status_code == 201 and project['state']['finalized'] is True


def test_problems_name_the_requests_downstream_of_a_cable(fresh):
    check = health.grid_check(FIVE, 'default', [], [FAR, NEAR])
    caused = {p['element']: p['caused_by'] for p in check['problems']}
    # line_5 feeds only house_5: the request at house_1 is upstream of it, on another part of the street.
    assert caused['line_5'] == ['far']
    assert caused['line_1'] == ['far', 'near'] and caused['transformer_1'] == ['far', 'near']
    assert caused['house_5'] == ['far', 'near']   # one feeder: both requests share line_1 with the path to house_5
    # A rejected request is connected at 0 kW: it causes nothing.
    rejected = health.grid_check(FIVE, 'default', [], [FAR, NEAR], {'near': {'key': 'reject'}})
    assert all(p['caused_by'] == ['far'] for p in rejected['problems'])
    # Additive: every field the problem had keeps its place.
    assert list(check['problems'][0])[:-1] == ['status', 'kind', 'element', 'value', 'baseline_value', 'limit', 'margin',
                                               'case', 'load_multiplier', 'text']


def test_a_voltage_problem_names_only_the_requests_on_its_feeder(fresh):
    far = {'id': 'far', 'kind': 'ev', 'bus_id': 'home_24', 'p_kw': 60}
    other = {'id': 'other', 'kind': 'ev', 'bus_id': 'home_45', 'p_kw': 11}   # on another feeder of the village
    check = health.grid_check(VILLAGE, 'default', [], [far, other])
    caused = {(p['kind'], p['element']): p['caused_by'] for p in check['problems']}
    assert caused[('voltage_low', 'home_24')] == ['far']
    assert caused[('transformer_loading', 'transformer_1')] == ['far', 'other']


def test_check_again_calculates_again_after_a_failure(fresh, monkeypatch):
    """A failed check is not cached: once the load flow works again, the same check is solved, not the old failure."""
    real = pandapower.runpp

    def runpp(net, **kwargs):
        raise LoadflowNotConverged('Power Flow nr did not converge after 10 iterations!')
    monkeypatch.setattr(pandapower, 'runpp', runpp)
    assert health.grid_check(FIVE, requests=[SMALL])['unresolved'] is True
    monkeypatch.setattr(pandapower, 'runpp', real)
    again = health.grid_check(FIVE, requests=[SMALL])
    assert not again.get('unresolved') and again['holds_new'] is True
