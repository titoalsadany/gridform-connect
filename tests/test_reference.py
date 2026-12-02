"""The in-app hand check: formulas versus the solver on the two-bus 400 V circuit."""
import math

import pytest
from fastapi.testclient import TestClient
from gridform.api import create_app
from gridform.reference import circuit


def test_default_case_hand_and_solver_agree():
    r = circuit()
    assert r['solver']['current_a'] == pytest.approx(r['hand']['current_a'], rel=0.02)
    assert r['hand']['current_a'] == pytest.approx(11000 / (math.sqrt(3) * 400), rel=1e-12)
    assert r['solver']['drop_v'] >= r['hand']['drop_v']
    assert r['difference']['drop_v'] == pytest.approx(r['solver']['drop_v'] - r['hand']['drop_v'])
    assert r['solver']['losses_w'] > 0


def test_resistive_case_matches_exact_two_bus_formula():
    # Same derivation as tests/test_physics_reference.py: V_r^2 - V_s V_r + R P_phi = 0.
    p_kw, length_m, r_per_km = 30, 500, 0.2
    r = circuit(p_kw=p_kw, length_m=length_m, r_ohm_per_km=r_per_km, x_ohm_per_km=0, cos_phi=1.0)
    resistance, vs, p_phase = r_per_km * length_m / 1000, 400 / math.sqrt(3), p_kw * 1000 / 3
    vr = (vs + math.sqrt(vs * vs - 4 * resistance * p_phase)) / 2
    current = p_phase / vr
    assert r['solver']['receiving_voltage_pu'] == pytest.approx(vr / vs, abs=1e-8)
    assert r['solver']['current_a'] == pytest.approx(current, abs=1e-5)
    assert r['solver']['losses_w'] == pytest.approx(3 * current ** 2 * resistance, abs=1e-3)


def test_gap_grows_with_load_and_length():
    small, big = circuit(p_kw=11, length_m=100), circuit(p_kw=100, length_m=800)
    assert big['difference']['drop_v'] > small['difference']['drop_v']
    assert big['solver']['drop_v'] >= big['hand']['drop_v']


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(tmp_path / 'studies.sqlite3'))


def test_route_default_and_validation(client):
    ok = client.post('/api/reference-circuit', json={})
    assert ok.status_code == 200
    assert ok.json()['solver']['current_a'] == pytest.approx(circuit()['solver']['current_a'])
    assert client.post('/api/reference-circuit', json={'p_kw': 0}).status_code == 422
    assert client.post('/api/reference-circuit', json={'length_m': 5000}).status_code == 422
    assert client.post('/api/reference-circuit', json={'cos_phi': 0.5}).status_code == 422
    assert client.post('/api/reference-circuit', json={'bogus': 1}).status_code == 422


def test_unsupplyable_load_is_422_with_plain_message(client):
    r = client.post('/api/reference-circuit', json={'p_kw': 250, 'length_m': 2000, 'r_ohm_per_km': 0.5})
    assert r.status_code == 422
    assert r.json()['error']['message'] == 'This load cannot be supplied over this cable: the power flow does not converge.'
