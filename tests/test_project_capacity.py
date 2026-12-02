from copy import deepcopy
import pytest
from gridform import project_capacity, projects


def file_state():
    state = projects.initial_state('five_house_v1', 'default').model_dump(mode='json')
    return {'versions': [{'state': state}]}


def fake_studies(monkeypatch, holds=lambda kw: kw <= 3, unresolved=lambda kw: False):
    project_capacity.health._CACHE.clear()
    calls = []
    def study(network_id, assumption, devices, repairs):
        calls.append((deepcopy(devices), deepcopy(repairs)))
        kw = devices[-1].p_kw
        return {'provenance': {'study_hash': str(kw)}, 'holds': holds(kw), 'unresolved': unresolved(kw)}
    monkeypatch.setattr(project_capacity.health, '_study', study)
    monkeypatch.setattr(project_capacity.health, 'summary', lambda result, info: {
        k: result[k] for k in ('holds', 'unresolved')})
    return calls


def test_exact_search_checks_nonmonotonic_powers_and_preserves_input(monkeypatch):
    calls = fake_studies(monkeypatch, holds=lambda kw: kw in (0, 2, 4))
    file = file_state()
    before = deepcopy(file)
    result = project_capacity.capacity(file, 0, 0, 'house_5', 'ev', 6)
    assert result['capacity_kw'] == 4
    assert [c[0][-1].p_kw for c in calls] == [0, 6, 5, 4]
    assert file == before


def test_unresolved_larger_candidate_prevents_maximum_claim(monkeypatch):
    fake_studies(monkeypatch, unresolved=lambda kw: kw == 5)
    result = project_capacity.capacity(file_state(), 0, 0, 'house_5', 'ev', 6)
    assert result['status'] == 'unresolved' and result['capacity_kw'] is None
    assert result['verified_feasible_kw'] == 3


def test_existing_violation_blocks_capacity(monkeypatch):
    calls = fake_studies(monkeypatch, holds=lambda kw: False)
    result = project_capacity.capacity(file_state(), 0, 0, 'house_5', 'pv', 6)
    assert result['status'] == 'baseline_violations' and result['capacity_kw'] is None
    assert len(calls) == 1


def test_repairs_and_decided_requests_are_in_each_trial(monkeypatch):
    calls = fake_studies(monkeypatch)
    file = file_state()
    st = file['versions'][0]['state']
    st['steps'][0]['kind'] = 'requests'
    st['repairs'] = [{'measure': {'kind': 'transformer_size', 'sn_kva': 630}}]
    st['requests'] = [{'id': 'limited', 'kind': 'ev', 'bus_id': 'house_1', 'p_kw': 11},
                      {'id': 'open', 'kind': 'pv', 'bus_id': 'house_2', 'p_kw': 5},
                      {'id': 'rejected', 'kind': 'ev', 'bus_id': 'house_3', 'p_kw': 22}]
    st['decisions'] = {'limited': {'key': 'limit_power', 'kw': 7}, 'rejected': {'key': 'reject'}}
    project_capacity.capacity(file, 0, 0, 'house_5', 'ev', 3)
    assert all([d.p_kw for d in devices[:-1]] == [7, 5, 0] for devices, repairs in calls)
    assert all(repairs[0].sn_kva == 630 for devices, repairs in calls)


def test_real_engine_capacity_checks_all_cases():
    result = project_capacity.capacity(file_state(), 0, 0, 'house_1', 'ev', 1)
    assert result['status'] == 'complete'
    assert result['capacity_kw'] in (0, 1)
    assert result['baseline']['holds']
    assert result['tested'][0]['cases']
    assert len(result['tested'][0]['cases']) == len(result['baseline']['cases'])


def test_api_ownership_revision_and_bounds(tmp_path):
    from fastapi.testclient import TestClient
    from gridform.api import create_app
    client = TestClient(create_app(tmp_path / 'capacity.sqlite3'))
    client.post('/api/auth/register', json={'username': 'alice', 'password': 'correct horse battery'})
    created = client.post('/api/grid-projects', json={'name': 'Capacity', 'network_id': 'five_house_v1',
                                                    'assumption': 'default'}).json()
    endpoint = f"/api/grid-projects/{created['project']['id']}/capacity"
    params = {'bus_id': 'house_1', 'cap_kw': 1}
    response = client.get(endpoint, params=params)
    assert response.status_code == 200, response.text
    assert response.json()['version'] == 0
    assert client.get(endpoint, params={**params, 'version': 3}).status_code == 404
    assert client.get(endpoint, params={**params, 'step': 9}).status_code == 404
    assert client.get(endpoint, params={**params, 'cap_kw': 61}).status_code == 422
    client.post('/api/auth/logout')
    assert client.get(endpoint, params=params).status_code == 401
    client.post('/api/auth/register', json={'username': 'other', 'password': 'correct horse battery'})
    assert client.get(endpoint, params=params).status_code == 404
