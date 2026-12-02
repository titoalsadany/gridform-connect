import pytest
from pydantic import ValidationError
from gridform import projects, project_research


def test_cohort_matches_total_power_at_same_home():
    state = projects.initial_state('five_house_v1', 'default').model_dump(mode='json')
    file = {'versions': [{'state': state}]}
    result = project_research.study(file, project_research.ResearchInput(homes=['house_3', 'house_5'], powers_kw=[0, 5]))
    assert result['status'] == 'complete'
    assert result['trials'][0] == result['baseline']
    assert result['trials'][1]['total_additional_kw'] == 10
    assert result['trials'][1]['study_hash'] != result['baseline']['study_hash']
    assert result['trials'][1]['vmin']['value'] < result['baseline']['vmin']['value']
    assert result['repairs_cost_eur'] == 0


@pytest.mark.parametrize('changes', [{'homes':['house_3','house_3']}, {'powers_kw':[61]}, {'powers_kw':[5,5]}])
def test_bad_research_input(changes):
    with pytest.raises(ValidationError):
        project_research.ResearchInput.model_validate({'homes':['house_3'], **changes})


def test_research_rejects_missing_version_and_other_network_home():
    state = projects.initial_state('five_house_v1', 'default').model_dump(mode='json')
    file = {'versions':[{'state':state}]}
    with pytest.raises(IndexError):
        project_research.study(file, project_research.ResearchInput(homes=['house_3'], version=9))
    with pytest.raises(ValueError):
        project_research.study(file, project_research.ResearchInput(homes=['home_24']))


def test_cohort_uses_saved_decisions_and_repairs():
    from gridform import health
    from gridform.models import ConnectionRequest
    state = projects.initial_state('five_house_v1', 'default').model_dump(mode='json')
    state['requests'] = [{'id':'existing', 'kind':'ev', 'bus_id':'house_5', 'p_kw':22, 'q_kvar':0}]
    state['decisions'] = {'existing':{'key':'limit_power','kw':4.2}}
    state['repairs'] = [{'measure':{'kind':'transformer_size','sn_kva':630},'reason':'grid','cost_eur':18000}]
    # The current step must own the edited state.
    state['steps'].append({'n':1,'kind':'requests','title':'Requests','note':''})
    file = {'versions':[{'state':projects.initial_state('five_house_v1','default').model_dump(mode='json')}, {'state':state}]}
    result = project_research.study(file, project_research.ResearchInput(homes=['house_3'], powers_kw=[0]))
    expected = health._study('five_house_v1','default',[ConnectionRequest(bus_id='house_5',p_kw=4.2)],
                             health._repairs([{'kind':'transformer_size','sn_kva':630}]))
    assert result['baseline']['study_hash'] == expected['provenance']['study_hash']
    assert result['repairs_cost_eur'] == 18000


def test_research_api_owner_and_input_scope(tmp_path):
    from fastapi.testclient import TestClient
    from gridform.api import create_app
    app = create_app(tmp_path / 'study.sqlite3')
    with TestClient(app) as client:
        assert client.post('/api/auth/register',json={'username':'researcher','password':'correct-horse-battery'}).status_code == 201
        project = client.post('/api/grid-projects',json={'name':'Research study','network_id':'five_house_v1','assumption':'default'}).json()
        url = '/api/grid-projects/' + project['project']['id'] + '/research'
        result = client.post(url,json={'homes':['house_3','house_5'],'powers_kw':[0,5]})
        assert result.status_code == 200, result.text
        assert result.json()['trials'][1]['total_additional_kw'] == 10
        assert client.post(url,json={'homes':['home_24']}).status_code == 422
        assert client.post(url,json={'homes':['house_3'],'version':9}).status_code == 404
        assert len(client.get('/api/grid-projects/'+project['project']['id']).json()['versions']) == 1
    with TestClient(app) as other:
        other.post('/api/auth/register',json={'username':'another','password':'correct-horse-battery'})
        assert other.post(url,json={'homes':['house_3']}).status_code == 404


def test_old_step_is_reproducible_after_newer_decision(monkeypatch):
    from copy import deepcopy
    from gridform import health
    first = projects.initial_state('five_house_v1', 'default').model_dump(mode='json')
    first['requests'] = [{'id': 'existing', 'kind': 'ev', 'bus_id': 'house_5', 'p_kw': 22}]
    first['steps'].append({'n': 1, 'kind': 'requests', 'title': 'Requests', 'note': ''})
    later = deepcopy(first)
    later['steps'].append({'n': 2, 'kind': 'decision', 'title': 'Rejected', 'note': ''})
    later['decisions']['existing'] = {'key': 'reject'}
    observed = []
    def run(network, assumption, devices, repairs):
        observed.append([d.p_kw for d in devices])
        return {'provenance': {'study_hash': 'test'}}
    monkeypatch.setattr(health, '_study', run)
    monkeypatch.setattr(health, 'summary', lambda result, info: {'holds': True, 'unresolved': False})
    file = {'versions': [{'state': first}, {'state': later}]}
    project_research.study(file, project_research.ResearchInput(homes=['house_3'], step=1, powers_kw=[0]))
    assert observed == [[22]]
    observed.clear()
    project_research.study(file, project_research.ResearchInput(homes=['house_3'], step=2, powers_kw=[0]))
    assert observed == [[0]]


def test_saved_research_survives_restart_and_is_owned(tmp_path):
    from fastapi.testclient import TestClient
    from gridform.api import create_app
    path = tmp_path / 'saved.sqlite3'
    with TestClient(create_app(path)) as client:
        client.post('/api/auth/register',json={'username':'researcher','password':'correct-horse-battery'})
        doc = client.post('/api/grid-projects',json={'name':'Research study','network_id':'five_house_v1','assumption':'default'}).json()
        project_id = doc['project']['id']
        result = client.post(f'/api/grid-projects/{project_id}/research',json={'homes':['house_3'],'powers_kw':[0,5]}).json()
        run_id = result['saved_run']['id']
        assert client.get('/api/studies').json()['studies'] == []
        assert client.post(f'/api/studies/{run_id}/reproduce').status_code == 404
    with TestClient(create_app(path)) as resumed:
        resumed.post('/api/auth/login',json={'username':'researcher','password':'correct-horse-battery'})
        runs = resumed.get(f'/api/grid-projects/{project_id}/research-runs?limit=1').json()['runs']
        assert runs[0]['id'] == run_id
        detail = resumed.get(f'/api/research-runs/{run_id}').json()
        assert detail['result']['trials'] == result['trials']
        assert detail['input']['state'] == {key: doc['state'][key] for key in detail['input']['state']}
        import io
        from openpyxl import load_workbook
        workbook = load_workbook(io.BytesIO(resumed.get(f'/api/grid-projects/{project_id}/results.xlsx').content))
        rows = list(workbook['Kapazitätsstudien'].values)
        assert len(rows) == 3
        assert rows[1][0] == run_id and rows[2][8] == 5
        download = resumed.get(f'/api/research-runs/{run_id}?download=true')
        assert download.status_code == 200 and 'attachment' in download.headers['content-disposition']
    with TestClient(create_app(path)) as other:
        other.post('/api/auth/register',json={'username':'outsider','password':'correct-horse-battery'})
        assert other.get(f'/api/research-runs/{run_id}').status_code == 404
        assert other.get(f'/api/grid-projects/{project_id}/research-runs').status_code == 404
