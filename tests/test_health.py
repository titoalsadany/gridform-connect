"""Grid health (zero requests, repair options) and the delta-only request check."""
from fastapi.testclient import TestClient
import pytest

from gridform import batch, health
from gridform.api import create_app

VILLAGE = 'simbench_rural3_v1'


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(tmp_path / 'studies.sqlite3'))


def test_village_stress_has_low_voltage_at_the_far_end_and_a_tap_step_that_holds(client):
    response = client.post('/api/grid-health', json={'network_id': VILLAGE, 'assumption': 'stress', 'repairs': []})
    assert response.status_code == 200
    out = response.json()
    baseline = out['baseline']
    assert baseline['holds'] is False
    assert len(baseline['cases']) == 24 and {round(c['load_multiplier'], 6) for c in baseline['cases']} == {0.7, 0.8, 0.9, 1.0}
    assert baseline['vmin']['element'] == 'home_24' and round(baseline['vmin']['value'], 4) == 0.8986
    assert baseline['binding']['kind'] == 'voltage_low' and baseline['binding']['margin'] < 0
    worst = out['problems'][0]
    assert worst['kind'] == 'voltage_low' and worst['element'] == 'home_24' and worst['value'] == baseline['vmin']['value']
    keys = [o['key'] for o in out['options']]
    assert keys[0] == 'tap_step:-1' and out['options'][0]['holds'] and out['options'][0]['cost_eur'] == 300
    assert out['options'][0]['measures'] == [{'kind': 'tap_step', 'steps': -1, 'to_bus': None}]
    assert 'raises every voltage' in out['options'][0]['title']
    assert {'tap_step:+1', 'transformer_size:630', 'parallel_cable:home_24'} <= set(keys)
    assert not next(o for o in out['options'] if o['key'] == 'tap_step:+1')['holds']
    holding = [o for o in out['options'] if o['holds']]
    assert [o['cost_eur'] for o in holding] == sorted(o['cost_eur'] for o in holding)
    assert out['studies'] <= health.MAX_STUDIES and len({o['study_hash'] for o in out['options']} | {out['study_hash']}) == out['studies']
    # The option's study is the grid-health baseline once the option is a repair.
    fixed = client.post('/api/grid-health', json={'network_id': VILLAGE, 'assumption': 'stress',
                                                  'repairs': [{'kind': 'tap_step', 'steps': -1, 'reason': 'grid'}]}).json()
    assert fixed['baseline']['holds'] and fixed['problems'] == [] and fixed['options'] == []
    assert fixed['study_hash'] == out['options'][0]['study_hash']


def test_health_carries_compact_cases_for_the_map(client):
    out = client.post('/api/grid-health', json={'network_id': VILLAGE, 'assumption': 'stress', 'repairs': []}).json()
    topology = client.get(f'/api/networks/{VILLAGE}/topology').json()
    cases = out['cases']
    assert len(cases) == len(out['baseline']['cases']) == 24 and 'last_1.0' in cases and 'pv_0.7' in cases
    for case in cases.values():
        assert set(case) >= {'V', 'L', 'T', 'ok'}
        assert len(case['V']) == len(topology['buses']) and len(case['L']) == len(topology['lines'])
    home_24 = [b['id'] for b in topology['buses']].index('home_24')
    assert min(c['V'][home_24] for c in cases.values()) == round(out['baseline']['vmin']['value'], 4) == 0.8986
    assert not all(c['ok'] for c in cases.values())
    tap = out['options'][0]
    assert tap['key'] == 'tap_step:-1' and set(tap['cases']) == set(cases)
    assert all(c['ok'] for c in tap['cases'].values())
    assert min(c['V'][home_24] for c in tap['cases'].values()) == round(tap['vmin']['value'], 4)


def test_compact_cases_flag_what_is_outside_a_limit_on_unrounded_values():
    # 0.89996 p.u. shows as 0.9 (4 decimals) but is below a 0.90 limit; 100.04 % shows as 100.0 but is above 100 %
    case = {"buses": [{"id": "b0", "vm_pu": 1.0}, {"id": "home_1", "vm_pu": 0.89996}, {"id": "home_2", "vm_pu": 0.9}],
            "lines": [{"id": "line_1", "loading_percent": 100.04}, {"id": "line_2", "loading_percent": 99.0}],
            "transformers": [{"id": "trafo", "loading_percent": 50.0}],
            "power_balance": {"loss_kw": 1.0, "source_kw": 10.0}, "within_limits": False,
            "violations": [{"kind": "voltage_low", "element": "home_1"}, {"kind": "line_loading", "element": "line_1"}]}
    out = batch._compact(case)
    assert out["V"][1] == 0.9 and out["L"][0] == 100.0
    assert out["out"] == {"V": [1], "L": [0], "T": []}


def test_health_cases_flag_the_violating_elements(client):
    out = client.post('/api/grid-health', json={'network_id': VILLAGE, 'assumption': 'stress', 'repairs': []}).json()
    home_24 = [b['id'] for b in client.get(f'/api/networks/{VILLAGE}/topology').json()['buses']].index('home_24')
    for case in out['cases'].values():
        assert case['ok'] == (case['out'] == {'V': [], 'L': [], 'T': []})
    assert any(home_24 in c['out']['V'] for c in out['cases'].values())


def test_check_blames_only_what_the_requests_change(client):
    def check(p_kw, decisions=None):
        response = client.post('/api/grid-check', json={
            'network_id': VILLAGE, 'assumption': 'stress', 'repairs': [],
            'requests': [{'id': 'r1', 'kind': 'ev', 'bus_id': 'home_24', 'p_kw': p_kw}], 'decisions': decisions or {}})
        assert response.status_code == 200
        return response.json()

    zero = check(0)
    assert zero['problems'] and {p['status'] for p in zero['problems']} == {'existing'}
    assert zero['holds_new'] is True and zero['summary']['holds'] is False
    big = check(22)
    assert big['holds_new'] is False
    blamed = [p for p in big['problems'] if p['status'] in ('new', 'worse')]
    assert blamed and blamed[0]['value'] != blamed[0]['baseline_value']
    assert check(22, {'r1': {'key': 'reject'}})['holds_new'] is True


def test_check_carries_compact_cases_of_the_joint_run_for_the_map(client):
    body = {'network_id': VILLAGE, 'assumption': 'stress', 'repairs': [],
            'requests': [{'id': 'r1', 'kind': 'ev', 'bus_id': 'home_24', 'p_kw': 22}]}
    out = client.post('/api/grid-check', json=body).json()
    zero = client.post('/api/grid-health', json={'network_id': VILLAGE, 'assumption': 'stress', 'repairs': []}).json()
    topology = client.get(f'/api/networks/{VILLAGE}/topology').json()
    home_24 = [b['id'] for b in topology['buses']].index('home_24')
    assert set(out['cases']) == set(zero['cases']) and len(out['cases']) == 24
    assert all(len(c['V']) == len(topology['buses']) and len(c['L']) == len(topology['lines']) for c in out['cases'].values())
    # the joint run with the 22 kW charger, not the zero-request grid
    assert min(c['V'][home_24] for c in out['cases'].values()) < min(c['V'][home_24] for c in zero['cases'].values()) - 0.005
    assert min(c['V'][home_24] for c in out['cases'].values()) == round(out['summary']['vmin']['value'], 4)


def test_worse_means_the_margin_dropped_by_more_than_the_tolerance():
    v = lambda kind, margin: {'kind': kind, 'margin': margin}
    assert health.status(v('voltage_low', -0.0020), None) == 'new'
    assert health.status(v('voltage_low', -0.0020), v('voltage_low', -0.0014)) == 'worse'
    assert health.status(v('voltage_low', -0.0018), v('voltage_low', -0.0014)) == 'existing'
    assert health.status(v('line_loading', -3.06), v('line_loading', -3.0)) == 'worse'
    assert health.status(v('transformer_loading', -3.04), v('transformer_loading', -3.0)) == 'existing'


def test_five_house_holds_with_no_options_and_cached_results_are_copies(client):
    body = {'network_id': 'five_house_v1'}
    first = client.post('/api/grid-health', json=body).json()
    assert first['baseline']['holds'] and first['problems'] == [] and first['options'] == []
    assert first['baseline']['vmin']['element'] == 'house_5'
    direct = health.grid_health('five_house_v1')
    direct['baseline']['holds'] = 'changed'
    assert health.grid_health('five_house_v1')['baseline']['holds'] is True
    assert client.post('/api/grid-health', json=body).json() == first


@pytest.mark.parametrize('path, body', [
    ('/api/grid-health', {'network_id': 'nope'}),
    ('/api/grid-health', {'network_id': 'five_house_v1', 'assumption': 'worst'}),
    ('/api/grid-check', {'network_id': 'nope', 'requests': [{'id': 'a', 'bus_id': 'house_1', 'p_kw': 1}]}),
    ('/api/grid-check', {'network_id': 'five_house_v1', 'assumption': 'worst',
                         'requests': [{'id': 'a', 'bus_id': 'house_1', 'p_kw': 1}]}),
    ('/api/grid-check', {'network_id': 'five_house_v1', 'requests': [{'id': 'a', 'bus_id': 'house_1', 'p_kw': 1}],
                         'decisions': {'b': {'key': 'reject'}}}),
    ('/api/grid-health', {'network_id': 'five_house_v1', 'repairs': [{'kind': 'tap_step', 'steps': -1}]}),
])
def test_bad_input_is_422(client, path, body):
    assert client.post(path, json=body).status_code == 422


def test_zero_check_is_the_grid_health_baseline_without_options():
    full = health.grid_health(VILLAGE, 'stress', [])
    zero = health.zero_check(VILLAGE, 'stress', [])
    assert zero['baseline'] == full['baseline'] and zero['problems'] == full['problems'] and zero['study_hash'] == full['study_hash']
    assert 'options' not in zero
    tapped = health.zero_check(VILLAGE, 'stress', [{'kind': 'tap_step', 'steps': -1}])
    assert tapped['baseline']['holds'] and tapped['problems'] == [] and tapped['study_hash'] == full['options'][0]['study_hash']


def test_no_second_cable_is_offered_to_a_bus_the_repairs_already_cable():
    from gridform import reinforce
    from gridform.models import Measure
    net, costs = health._Net(VILLAGE).net, reinforce.checked_costs()
    found = [{'kind': 'voltage_low', 'element': 'home_24'}]
    keys = lambda repairs: [key for key, _, _ in health._candidates(net, repairs, found, costs)]
    assert 'parallel_cable:home_24' in keys([])
    assert not any(k.startswith('parallel_cable') for k in keys([Measure(kind='parallel_cable', to_bus='home_24')]))
