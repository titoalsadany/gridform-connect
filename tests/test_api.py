"""Real-engine API integration and immutable snapshot behavior."""
import json
from fastapi.testclient import TestClient
import pytest
from gridform.api import create_app
from pandapower.powerflow import LoadflowNotConverged


@pytest.fixture
def app(tmp_path):
    return create_app(tmp_path / 'studies.sqlite3')


def test_real_study_survives_restart_and_reproduction(app):
    client = TestClient(app)
    response = client.post('/api/studies', json={'request': {'p_kw': 5}})
    assert response.status_code == 201
    original = response.json()
    assert original['result']['status'] == 'ok'
    assert original['result']['summary']['robustness'] == 'mixed_across_samples'
    assert original['parent_id'] is None
    assert len(original['result']['cases']) == 6
    assert TestClient(app).get(f'/api/studies/{original["id"]}').status_code == 404
    restarted = TestClient(create_app(app.state.store.path), cookies=client.cookies)
    assert restarted.get(f'/api/studies/{original["id"]}').json() == original
    assert restarted.get('/api/studies').json()['studies'][0]['id'] == original['id']
    download = restarted.get(f'/api/studies/{original["id"]}/export')
    assert json.loads(download.content) == original
    assert 'attachment' in download.headers['content-disposition']
    new = restarted.post(f'/api/studies/{original["id"]}/reproduce')
    assert new.status_code == 201
    recreated = new.json()
    assert recreated['study']['id'] != original['id']
    assert recreated['study']['parent_id'] == original['id']
    assert recreated['comparison'] == {'same_study_hash': True, 'identical_result': True}
    assert recreated['note'] == 'Studies saved before the six-case update have a different study hash; compare the verdict.'
    assert restarted.get(f'/api/studies/{original["id"]}').json() == original
    assert len(restarted.get('/api/studies').json()['studies']) == 2


@pytest.mark.parametrize('body', [
    {'request': {'p_kw': -1}}, {'request': {'p_kw': 1000}},
    {'request': {'bus_id': 'not-real'}}, {'extra': 'silently ignore?'}])
def test_invalid_requests_never_save_study(app, body):
    client = TestClient(app)
    response = client.post('/api/studies', json=body)
    assert response.status_code == 422
    assert response.json()['error']['code'] in ('invalid_input', 'unsupported_study')
    assert client.get('/api/studies').json() == {'studies': []}


def test_nonfinite_input_returns_serializable_error(app):
    response = TestClient(app).post('/api/studies', content='{"request":{"p_kw":NaN}}', headers={'Content-Type': 'application/json'})
    assert response.status_code == 422
    assert response.json()['error']['code'] == 'invalid_input'


def test_missing_history_and_bounded_pagination(app):
    client = TestClient(app)
    for suffix in ('', '/export', '/reproduce'):
        response = client.post('/api/studies/missing'+suffix) if suffix == '/reproduce' else client.get('/api/studies/missing'+suffix)
        assert response.status_code == 404
        assert response.json()['error']['code'] == 'study_not_found'
    assert client.get('/api/studies?limit=101').status_code == 422
    assert client.get('/api/studies?limit=0').status_code == 422


def test_busy_calculation_does_not_save(app):
    client = TestClient(app)
    app.state.calculation_wait_s = 0      # refuse at once instead of waiting for the turn
    app.state.calculation_lock.acquire()
    try:
        response = client.post('/api/studies', json={})
        assert response.status_code == 409
        assert response.json()['error']['code'] == 'calculation_busy'
    finally:
        app.state.calculation_lock.release()
    assert client.get('/api/studies').json()['studies'] == []


def test_solver_failure_is_saved_as_inconclusive(app, monkeypatch):
    from gridform import engine
    def fail(*args, **kwargs):
        raise LoadflowNotConverged('Injected failure')
    monkeypatch.setattr(engine.pp, 'runpp', fail)
    client = TestClient(app)
    response = client.post('/api/studies', json={})
    assert response.status_code == 201
    result = response.json()['result']
    assert result['status'] == 'error'
    assert result['summary']['robustness'] == 'indeterminate'
    assert client.get('/api/studies').json()['studies'][0]['status'] == 'error'


def test_network_registry_and_cross_network_validation(app):
    client = TestClient(app)
    catalog = client.get('/api/networks')
    assert catalog.status_code == 200
    ids = {item['id'] for item in catalog.json()['networks']}
    assert {'five_house_v1', 'four_bus_example_v1'} <= ids
    detail = client.get('/api/networks/four_bus_example_v1').json()
    assert detail['connection_buses'] == ['benchmark_2', 'benchmark_3']
    assert detail['edges'] and detail['model_hash']
    assert client.get('/api/networks/unknown').status_code == 404
    response = client.post('/api/studies', json={'network_id': 'four_bus_example_v1', 'request': {'bus_id': 'house_5'}})
    assert response.status_code == 422
    assert client.get('/api/studies').json()['studies'] == []


def test_a_capacity_map_without_a_shipped_file_is_calculated_without_blocking_the_server(app, tmp_path, monkeypatch):
    """The route answers 202 while the map is calculated in the background; another calculation still runs."""
    import threading
    from gridform import hosting
    release, started = threading.Event(), threading.Event()
    fake = {"network": "simbench_rural3_v1", "ev": {}, "pv": {}}

    def slow(network_id):
        started.set()
        release.wait(60)
        return fake
    monkeypatch.setattr(hosting, "compute", slow)
    monkeypatch.setattr(hosting, "_cache", lambda network_id: tmp_path / f"hosting_{network_id}.json")
    monkeypatch.setattr(hosting, "_results", {}, raising=False)
    monkeypatch.setattr(hosting, "_jobs", {}, raising=False)
    monkeypatch.setattr(hosting, "_failed", {}, raising=False)
    client, box = TestClient(app), {}
    asking = threading.Thread(target=lambda: box.update(r=client.get('/api/networks/simbench_rural3_v1/hosting')))
    asking.start()
    asking.join(15)
    try:
        assert started.is_set() and 'r' in box, "the route waits for the calculation"
        assert box['r'].status_code == 202
        assert box['r'].json() == {'status': 'computing', 'network_id': 'simbench_rural3_v1', 'message': hosting.COMPUTING}
        assert client.post('/api/studies', json={'request': {'p_kw': 5}}).status_code == 201
        assert client.get('/api/networks/simbench_rural3_v1/hosting').status_code == 202   # one calculation per network
        assert len(hosting._jobs) == 1
    finally:
        release.set()
        asking.join(30)
        for job in list(hosting._jobs.values()):
            job.join(30)
    done = client.get('/api/networks/simbench_rural3_v1/hosting')
    assert done.status_code == 200 and done.json() == fake
    assert json.loads((tmp_path / "hosting_simbench_rural3_v1.json").read_text()) == fake      # written to the cache path


def test_second_calculation_waits_for_its_turn(app):
    """A calculation that arrives while another runs waits and then succeeds; only a too-long wait is refused."""
    import threading
    client = TestClient(app)
    app.state.calculation_wait_s = 30
    app.state.calculation_lock.acquire()
    threading.Timer(0.5, app.state.calculation_lock.release).start()
    response = client.post('/api/studies', json={})
    assert response.status_code == 201, response.text
    app.state.calculation_wait_s = 0.2
    with app.state.calculation_lock:
        late = client.post('/api/studies', json={})
    assert late.status_code == 409 and late.json()['error']['code'] == 'calculation_busy'


def test_waiting_is_capped_and_never_blocks_other_routes(app):
    """Waiters beyond the cap are refused at once; an import waiting for its turn leaves the server answering."""
    import threading, time
    client = TestClient(app)
    app.state.calculation_wait_s = 30
    app.state.calculation_max_waiting = 0
    with app.state.calculation_lock:
        t = time.time()
        refused = client.post('/api/studies', json={})
        assert refused.status_code == 409 and time.time() - t < 5
    app.state.calculation_max_waiting = 8
    app.state.calculation_wait_s = 3
    with TestClient(app) as shared:           # one event loop for both requests, as in the real server
        app.state.calculation_lock.acquire()
        try:
            worker = threading.Thread(target=lambda: shared.post('/api/networks/import?filename=net.json', content=b'{}'))
            worker.start()
            time.sleep(0.5)
            t = time.time()
            assert shared.get('/api/health').status_code == 200
            assert time.time() - t < 1.5      # the import waits in a worker thread, not on the event loop
        finally:
            app.state.calculation_lock.release()
        worker.join()


def test_batch_checks_every_request_on_the_applied_grid_measures(app):
    client = TestClient(app)
    csv = b'id,kind,bus,p_kw\nNA-2611,ev,24,22\n'
    url = '/api/batch?filename=requests.csv&network=simbench_rural3_v1'
    plain = client.post(url, content=csv).json()
    tap = [{'kind': 'tap_step', 'steps': -1}]
    tapped = client.post(url + '&applied=' + json.dumps(tap), content=csv).json()
    lowest = lambda cases: min(min(c['V']) for c in cases.values())
    before, after = plain['variants']['NA-2611'], tapped['variants']['NA-2611']
    assert 'measures' not in before and after['measures'] == [{'kind': 'tap_step', 'steps': -1, 'to_bus': None}]
    assert before['rob'] == 'mixed_across_samples' and after['rob'] == 'within_limits_all_samples'
    assert lowest(after['cases']) > lowest(before['cases']) + 0.02
    assert lowest(tapped['base']) > lowest(plain['base']) + 0.02   # the baseline has the measure too
    assert after['hash'] != before['hash']


def test_batch_checks_on_the_project_load_assumption(app):
    """A project under the stress test (70-100 % load) checks its requests on that range, not the network's default."""
    client = TestClient(app)
    csv = b'id,kind,bus,p_kw\nNA-2611,ev,24,22\n'
    url = '/api/batch?filename=requests.csv&network=simbench_rural3_v1'
    lowest = lambda cases: min(min(c['V']) for c in cases.values())
    plain = client.post(url, content=csv).json()
    default = client.post(url + '&assumption=default', content=csv).json()
    stress = client.post(url + '&assumption=stress', content=csv).json()
    assert default['variants']['NA-2611']['hash'] == plain['variants']['NA-2611']['hash']   # default is what it was
    assert lowest(stress['variants']['NA-2611']['cases']) < lowest(default['variants']['NA-2611']['cases']) - 0.005
    assert lowest(stress['base']) < lowest(default['base'])
    assert stress['variants']['NA-2611']['hash'] != default['variants']['NA-2611']['hash']


def test_fixes_and_reinforce_use_the_load_assumption(app):
    client = TestClient(app)
    body = {'network_id': 'simbench_rural3_v1', 'request': {'kind': 'ev', 'bus_id': 'home_24', 'p_kw': 22}}
    lowest = lambda run: min(min(c['V']) for c in run['cases'].values())
    default, stress = (client.post('/api/fixes', json={**body, 'assumption': a}).json() for a in ('default', 'stress'))
    assert lowest(stress['original']) < lowest(default['original']) - 0.005
    default, stress = (client.post('/api/reinforce', json={**body, 'assumption': a}).json() for a in ('default', 'stress'))
    # at 100 % load the transformer, not the voltage at Home 24, binds first
    assert default['original']['binding']['kind'] == 'voltage_low' and stress['original']['binding']['kind'] == 'transformer_loading'
    assert stress['original']['study_hash'] != default['original']['study_hash']


@pytest.mark.parametrize('route', ['/api/batch', '/api/fixes', '/api/reinforce', '/api/timeseries'])
def test_an_unknown_load_assumption_is_refused(app, route):
    client = TestClient(app)
    if route == '/api/batch':
        response = client.post(route + '?filename=r.csv&network=simbench_rural3_v1&assumption=extreme', content=b'id,kind,bus,p_kw\nA,ev,24,22\n')
    else:
        response = client.post(route, json={'network_id': 'simbench_rural3_v1', 'assumption': 'extreme',
                                            'request': {'kind': 'ev', 'bus_id': 'home_24', 'p_kw': 22}})
    assert response.status_code == 422
    assert 'assumption' in json.dumps(response.json())


def test_the_day_simulation_echoes_the_load_assumption(app):
    body = {'network_id': 'simbench_rural3_v1', 'request': {'kind': 'ev', 'bus_id': 'home_24', 'p_kw': 11}, 'assumption': 'stress'}
    out = TestClient(app).post('/api/timeseries', json=body).json()
    assert out['assumption'] == 'stress' and out['scenarios']


@pytest.mark.parametrize('applied', ['[{"kind": "tap_step", "steps": 0}]', 'not json', '[{"kind": "parallel_cable"}]',
                                     json.dumps([{'kind': 'tap_step', 'steps': 1}] * 5)])
def test_batch_refuses_invalid_applied_measures(app, applied):
    response = TestClient(app).post('/api/batch?filename=requests.csv&network=simbench_rural3_v1&applied=' + applied,
                                    content=b'id,kind,bus,p_kw\nNA-2611,ev,24,22\n')
    assert response.status_code == 422
    assert response.json()['error']['details'][0]['field'] == 'applied'


EIGHT = [{'kind': 'transformer_size', 'sn_kva': 630}, {'kind': 'tap_step', 'steps': -1},
         *[{'kind': 'parallel_cable', 'to_bus': f'home_{i}'} for i in range(1, 7)]]


@pytest.mark.parametrize('model', ['FixInput', 'ReinforceInput', 'DayInput', 'BatteryInput', 'RuleInput', 'YearInput'])
def test_request_routes_take_as_many_grid_measures_as_a_project_holds(model):
    from gridform import api, health
    field = 'applied' if model in ('FixInput', 'ReinforceInput') else 'measures'
    body = {'network_id': 'simbench_rural3_v1', 'request': {'kind': 'ev', 'bus_id': 'home_24', 'p_kw': 11}}
    assert health.MAX_REPAIRS == len(EIGHT)
    assert len(getattr(getattr(api, model).model_validate({**body, field: EIGHT}), field)) == len(EIGHT)
    with pytest.raises(ValueError):
        getattr(api, model).model_validate({**body, field: EIGHT + [{'kind': 'parallel_cable', 'to_bus': 'home_7'}]})


def test_batch_refuses_more_measures_than_a_project_holds_and_two_tap_steps(app):
    url = '/api/batch?filename=requests.csv&network=simbench_rural3_v1&applied='
    csv = b'id,kind,bus,p_kw\nNA-2611,ev,24,22\n'
    for applied in (EIGHT + [{'kind': 'parallel_cable', 'to_bus': 'home_7'}], [{'kind': 'tap_step', 'steps': 1}] * 2):
        response = TestClient(app).post(url + json.dumps(applied), content=csv)
        assert response.status_code == 422 and response.json()['error']['details'][0]['field'] == 'applied', applied
