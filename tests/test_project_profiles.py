"""Saved-plan day studies preserve request decisions and equipment context."""
from copy import deepcopy

import pytest
from fastapi.testclient import TestClient
from gridform import project_profiles
from gridform.api import create_app


def project_file():
    state = {'network_id': 'simbench_urban6_v1', 'assumption': 'stress',
             'repairs': [{'measure': {'kind': 'transformer_size', 'sn_kva': 800}, 'reason': 'grid', 'cost_eur': 1}],
             'requests': [{'id': 'selected', 'kind': 'ev', 'bus_id': 'home_3', 'p_kw': 22},
                          {'id': 'approved', 'kind': 'pv', 'bus_id': 'home_4', 'p_kw': 10},
                          {'id': 'open', 'kind': 'ev', 'bus_id': 'home_5', 'p_kw': 11}],
             'decisions': {'selected': {'key': 'limit_power', 'kw': 7}, 'approved': {'key': 'as_is'}},
             'steps': [{'n': 0, 'kind': 'original', 'title': 'Original grid', 'note': ''},
                       {'n': 1, 'kind': 'requests', 'title': 'Requests', 'note': ''}], 'finalized': False}
    return {'versions': [{'state': state}]}


def test_day_uses_selected_decision_repairs_and_decided_others(monkeypatch):
    file = project_file()
    untouched = deepcopy(file)
    observed = {}
    def run(network, request, **kwargs):
        observed.update(network=network, request=request, **kwargs)
        return {'scenarios': []}
    monkeypatch.setattr(project_profiles.timeseries, 'simulate', run)
    granted = project_profiles.simulate(file, 0, 1, 'selected')
    assert observed['request'].p_kw == 7
    assert observed['existing'][0].p_kw == 10
    assert len(observed['existing']) == 1
    assert observed['measures'][0].sn_kva == 800
    assert observed['control'] is False
    assert granted['context']['requested_kw'] == 22
    assert granted['context']['simulated_kw'] == 7
    assert granted['context']['undecided_other_requests'] == ['open']
    project_profiles.simulate(file, 0, 1, 'selected', basis='requested')
    assert observed['request'].p_kw == 22
    assert file == untouched


def test_rejected_device_is_not_simulated(monkeypatch):
    file = project_file()
    file['versions'][0]['state']['decisions']['selected'] = {'key': 'reject'}
    def unexpected(*args, **kwargs):
        pytest.fail('A rejected connection must not run a zero-power charging schedule')
    monkeypatch.setattr(project_profiles.timeseries, 'simulate', unexpected)
    result = project_profiles.simulate(file, 0, 1, 'selected')
    assert result['status'] == 'not_connected'
    assert result['simulation'] is None


def test_profile_endpoint_is_owned_and_versioned(tmp_path, monkeypatch):
    client = TestClient(create_app(tmp_path / 'db.sqlite3'))
    client.post('/api/auth/register', json={'username': 'alice', 'password': 'profile-test-password'})
    doc = client.post('/api/grid-projects', json={'name': 'Day', 'network_id': 'simbench_urban6_v1', 'assumption': 'default'}).json()
    pid = doc['project']['id']
    captured = {}
    def run(file, n, k, rid, *args):
        captured.update(n=n, k=k, rid=rid)
        return {'status': 'complete', 'context': {'version': n, 'step': k}}
    monkeypatch.setattr(project_profiles, 'simulate', run)
    assert client.get(f'/api/grid-projects/{pid}/profiles?request_id=R1&version=0&step=0').status_code == 200
    assert captured == {'n': 0, 'k': 0, 'rid': 'R1'}
    assert client.get(f'/api/grid-projects/{pid}/profiles?request_id=R1&version=2').status_code == 404
    client.post('/api/auth/logout')
    assert client.get(f'/api/grid-projects/{pid}/profiles?request_id=R1').status_code == 401


def test_old_step_excludes_later_decision_and_repair(monkeypatch):
    file = project_file()
    first = deepcopy(file['versions'][0])
    newer = deepcopy(first)
    newer['state']['steps'].append({'n': 2, 'kind': 'decision', 'title': 'Limit changed', 'note': ''})
    newer['state']['decisions']['selected']['kw'] = 3
    newer['state']['repairs'][0]['measure']['sn_kva'] = 1000
    file['versions'].append(newer)
    captured = {}
    def run(network, request, **kwargs):
        captured.update(power=request.p_kw, size=kwargs['measures'][0].sn_kva)
        return {'scenarios': []}
    monkeypatch.setattr(project_profiles.timeseries, 'simulate', run)
    project_profiles.simulate(file, 1, 1, 'selected')
    assert captured == {'power': 7, 'size': 800}
    project_profiles.simulate(file, 1, 2, 'selected')
    assert captured == {'power': 3, 'size': 1000}


def test_numerical_failure_never_reports_complete(monkeypatch):
    def failed(*args, **kwargs):
        raise FloatingPointError('invalid voltage')
    monkeypatch.setattr(project_profiles.timeseries, 'simulate', failed)
    with pytest.raises(ValueError, match='numerical error'):
        project_profiles.simulate(project_file(), 0, 1, 'selected')


def test_original_step_does_not_inherit_newer_requests():
    with pytest.raises(ValueError, match='present in this saved step'):
        project_profiles.simulate(project_file(), 0, 0, 'selected')


def test_nonfinite_result_is_not_published(monkeypatch):
    monkeypatch.setattr(project_profiles.timeseries, 'simulate',
                        lambda *args, **kwargs: {'scenarios': [{'series': {'v_min': [float('nan')]}}]})
    with pytest.raises(ValueError, match='non-finite'):
        project_profiles.simulate(project_file(), 0, 1, 'selected')
