import json
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile
import pytest
from gridform.project_powerfactory import bundle


def project():
    return json.loads((Path(__file__).parents[1] / 'src/gridform/data/demo_projects/city-today-checked-reinforcement.gridform.json').read_text())


def test_saved_city_export_matches_production_cases():
    with ZipFile(BytesIO(bundle(project()))) as archive:
        study = json.loads(archive.read('study.json'))
        assert study['state']['repairs']
        assert len(study['cases']) >= 6
        for case in study['cases']:
            assert case['file'] in archive.namelist()
            expected = json.loads(archive.read(case['file'].replace('.dgs', '.expected.json')))
            assert expected['summary']['status'] == 'ok'
        assert 'negative PQ' in archive.read('READ_ME.txt').decode()


@pytest.mark.parametrize('version,step', [(-1,None),(999,None),(None,-1),(None,999)])
def test_bad_selection_rejected(version, step):
    with pytest.raises(IndexError):
        bundle(project(), version, step)


def test_export_api_ownership_and_selection(tmp_path):
    from fastapi.testclient import TestClient
    from gridform.api import create_app
    app = create_app(tmp_path / 'test.sqlite3')
    with TestClient(app) as owner, TestClient(app) as other:
        for client, name in ((owner, 'owner'), (other, 'other')):
            assert client.post('/api/auth/register', json={'username': name, 'password': 'correct horse battery'}).status_code == 201
        created = owner.post('/api/grid-projects', json={'name':'City export', 'network_id':'simbench_urban6_v1', 'assumption':'stress'})
        pid = created.json()['project']['id']
        url = f'/api/grid-projects/{pid}/powerfactory.zip'
        assert other.get(url).status_code == 404
        assert owner.get(url + '?version=999').status_code == 404
        response = owner.get(url + '?version=0&step=0')
        assert response.status_code == 200, response.text
        with ZipFile(BytesIO(response.content)) as archive:
            assert json.loads(archive.read('study.json'))['step'] == 0
