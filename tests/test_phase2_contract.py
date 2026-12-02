"""Independent contract check: reproduction detects changed models and retains history."""
from fastapi.testclient import TestClient
from gridform.api import create_app
from gridform.network import NETWORK_SPEC


def test_reproduction_detects_model_drift_and_preserves_original(tmp_path, monkeypatch):
    with TestClient(create_app(tmp_path / 'studies.sqlite3')) as client:
        original_response = client.post('/api/studies', json={'request': {'p_kw': 5}})
        assert original_response.status_code == 201
        original = original_response.json()
        changed_line = {**NETWORK_SPEC['line'], 'length_km': 0.081}
        monkeypatch.setitem(NETWORK_SPEC, 'line', changed_line)
        response = client.post('/api/studies/' + original['id'] + '/reproduce')
        assert response.status_code == 201
        reproduction = response.json()
        assert reproduction['comparison'] == {'same_study_hash': False, 'identical_result': False}
        assert reproduction['study']['parent_id'] == original['id']
        assert client.get('/api/studies/' + original['id']).json() == original
