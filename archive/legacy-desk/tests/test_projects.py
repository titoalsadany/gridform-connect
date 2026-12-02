"""Accounts, sessions and saved projects: the tool stays open without an account."""
import asyncio
import json
import sqlite3
import threading
from fastapi.testclient import TestClient
import pytest
from gridform.api import create_app

PASSWORD = 'correct horse battery'
STATE = {'network_id': 'simbench_rural3_v1', 'mode': 'queue',
         'requests': [{'id': 'r1', 'kind': 'ev', 'bus_id': 'b1', 'p_kw': 11}, {'id': 'r2', 'kind': 'pv', 'bus_id': 'b2', 'p_kw': 8}]}


@pytest.fixture
def app(tmp_path):
    return create_app(tmp_path / 'studies.sqlite3')


def signed_up(app, username='alice'):
    client = TestClient(app)
    assert client.post('/api/auth/register', json={'username': username, 'password': PASSWORD}).status_code == 201
    return client


def db(app):
    return sqlite3.connect(app.state.store.path)


def test_project_round_trip(app):
    client = TestClient(app)
    assert client.get('/api/auth/me').json() == {'user': None, 'accounts': True}
    registered = client.post('/api/auth/register', json={'username': 'Alice', 'password': PASSWORD})
    assert registered.json() == {'user': {'username': 'alice'}}
    assert PASSWORD not in registered.text and client.cookies['gridform_session'] not in registered.text
    assert client.get('/api/auth/me').json() == {'user': {'username': 'alice'}, 'accounts': True}
    created = client.post('/api/projects', json={'name': '  Village feeder  ', 'state': STATE})
    assert created.status_code == 201
    project = created.json()
    assert project['name'] == 'Village feeder' and project['state'] == STATE
    assert (project['network_id'], project['request_count']) == ('simbench_rural3_v1', 2)
    listed = client.get('/api/projects').json()['projects']
    assert listed == [{key: project[key] for key in ('id', 'name', 'network_id', 'request_count', 'created_at', 'updated_at')}]
    assert client.get(f'/api/projects/{project["id"]}').json() == project
    changed = client.put(f'/api/projects/{project["id"]}', json={'state': {**STATE, 'requests': []}}).json()
    assert changed['name'] == 'Village feeder' and changed['request_count'] == 0 and changed['updated_at'] >= project['updated_at']
    renamed = client.put(f'/api/projects/{project["id"]}', json={'name': 'Renamed'}).json()
    assert renamed['name'] == 'Renamed' and renamed['state'] == changed['state']
    assert client.put(f'/api/projects/{project["id"]}', json={}).status_code == 422
    assert client.delete(f'/api/projects/{project["id"]}').status_code == 204
    assert client.get(f'/api/projects/{project["id"]}').status_code == 404
    assert client.get('/api/projects').json() == {'projects': []}


def test_duplicate_and_invalid_registrations(app):
    signed_up(app)
    client = TestClient(app)
    taken = client.post('/api/auth/register', json={'username': 'ALICE', 'password': PASSWORD})
    assert taken.status_code == 409 and taken.json()['error']['code'] == 'username_taken'
    for body in ({'username': 'ab', 'password': PASSWORD}, {'username': 'a' * 33, 'password': PASSWORD},
                 {'username': 'bad name', 'password': PASSWORD}, {'username': 'bob', 'password': 'short'},
                 {'username': 'bob', 'password': 'x' * 129}):
        response = client.post('/api/auth/register', json=body)
        assert response.status_code == 422 and PASSWORD not in response.text


def test_wrong_password_and_unknown_user_look_the_same(app):
    signed_up(app)
    client = TestClient(app)
    wrong = client.post('/api/auth/login', json={'username': 'alice', 'password': 'not the password'})
    unknown = client.post('/api/auth/login', json={'username': 'nobody', 'password': 'not the password'})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json() == {'error': {'code': 'sign_in_failed', 'message': 'Wrong username or password.'}}
    assert 'gridform_session' not in client.cookies
    assert client.post('/api/auth/login', json={'username': 'ALICE', 'password': PASSWORD}).json() == {'user': {'username': 'alice'}}


def test_passwords_are_salted_hashes(app):
    signed_up(app, 'alice'), signed_up(app, 'bob')
    with db(app) as conn:
        rows = conn.execute('SELECT salt, password_hash FROM users ORDER BY username').fetchall()
    (salt_a, hash_a), (salt_b, hash_b) = rows
    assert PASSWORD.encode() not in (hash_a, hash_b) and PASSWORD.encode() not in hash_a + hash_b
    assert salt_a != salt_b and hash_a != hash_b


def test_session_cookie_attributes(app, tmp_path, monkeypatch):
    header = signed_up(app).post('/api/auth/login', json={'username': 'alice', 'password': PASSWORD}).headers['set-cookie']
    assert 'gridform_session=' in header and 'HttpOnly' in header and 'SameSite=lax' in header and 'Path=/' in header
    assert f'Max-Age={14 * 86400}' in header
    assert 'Secure' not in header
    with db(app) as conn:
        assert all(len(token_hash) == 64 for (token_hash,) in conn.execute('SELECT token_hash FROM sessions'))
    monkeypatch.setenv('GRIDFORM_SECURE_COOKIES', '1')
    secure = TestClient(create_app(tmp_path / 'secure.sqlite3'))
    assert 'Secure' in secure.post('/api/auth/register', json={'username': 'alice', 'password': PASSWORD}).headers['set-cookie']
    login = secure.post('/api/auth/login', json={'username': 'alice', 'password': PASSWORD}).headers['set-cookie']
    assert 'Secure' in login and 'HttpOnly' in login and 'SameSite=lax' in login and f'Max-Age={14 * 86400}' in login


def test_other_users_projects_are_not_found(app):
    alice, bob = signed_up(app, 'alice'), signed_up(app, 'bob')
    project_id = alice.post('/api/projects', json={'name': 'Mine', 'state': STATE}).json()['id']
    for response in (bob.get(f'/api/projects/{project_id}'), bob.put(f'/api/projects/{project_id}', json={'name': 'Taken'}),
                     bob.delete(f'/api/projects/{project_id}')):
        assert response.status_code == 404
        assert response.json()['error']['code'] == 'project_not_found'
    assert bob.get('/api/projects').json() == {'projects': []}
    assert alice.get(f'/api/projects/{project_id}').json()['name'] == 'Mine'


def test_tool_works_signed_out_but_projects_need_an_account(app):
    client = TestClient(app)
    assert client.get('/api/health').status_code == 200
    assert client.post('/api/studies', json={'request': {'p_kw': 5}}).status_code == 201
    assert client.get('/api/auth/me').status_code == 200
    for response in (client.get('/api/projects'), client.post('/api/projects', json={'name': 'x', 'state': {}}),
                     client.get('/api/projects/any'), client.put('/api/projects/any', json={'name': 'x'}),
                     client.delete('/api/projects/any')):
        assert response.status_code == 401
        assert response.json() == {'error': {'code': 'sign_in_required', 'message': 'Sign in to save and open projects.'}}


def test_logout_invalidates_the_session(app):
    client = signed_up(app)
    token = client.cookies['gridform_session']
    assert client.post('/api/auth/logout').json() == {'user': None}
    assert client.get('/api/auth/me').json()['user'] is None
    replay = TestClient(app, cookies={'gridform_session': token})
    assert replay.get('/api/auth/me').json() == {'user': None, 'accounts': True}
    assert replay.get('/api/projects').status_code == 401


def test_expired_session_is_rejected(app):
    client = signed_up(app)
    assert client.get('/api/projects').status_code == 200
    with db(app) as conn:
        conn.execute("UPDATE sessions SET expires_at='2000-01-01T00:00:00+00:00'")
    assert client.get('/api/auth/me').json()['user'] is None
    assert client.get('/api/projects').status_code == 401


def test_sixth_failed_login_is_throttled(app):
    signed_up(app)
    client = TestClient(app)
    for _ in range(5):
        assert client.post('/api/auth/login', json={'username': 'alice', 'password': 'wrong password'}).status_code == 401
    throttled = client.post('/api/auth/login', json={'username': 'alice', 'password': PASSWORD})
    assert throttled.status_code == 429 and throttled.json()['error']['code'] == 'too_many_attempts'
    with db(app) as conn:
        conn.execute("UPDATE login_failures SET at='2000-01-01T00:00:00+00:00'")
    assert client.post('/api/auth/login', json={'username': 'alice', 'password': PASSWORD}).status_code == 200


def test_project_limits(app):
    client = signed_up(app)
    oversize = client.post('/api/projects', json={'name': 'Big', 'state': {'blob': 'x' * 300_001}})
    assert oversize.status_code == 422 and oversize.json()['error']['code'] == 'too_large'
    for name in ('', '   ', 'x' * 81):
        assert client.post('/api/projects', json={'name': name, 'state': {}}).status_code == 422
    assert client.post('/api/projects', json={'name': 'List', 'state': []}).status_code == 422
    nan = client.post('/api/projects', content='{"name":"n","state":{"v":NaN}}', headers={'Content-Type': 'application/json'})
    assert nan.status_code == 422
    for i in range(50):
        assert client.post('/api/projects', json={'name': f'p{i}', 'state': {}}).status_code == 201
    full = client.post('/api/projects', json={'name': 'one more', 'state': {}})
    assert full.status_code == 422 and full.json()['error']['code'] == 'too_many_projects'


def test_cross_site_requests_are_blocked(app):
    client = signed_up(app)
    evil = {'Origin': 'https://evil.example'}
    for response in (client.post('/api/projects', json={'name': 'x', 'state': {}}, headers=evil),
                     client.post('/api/auth/login', json={'username': 'alice', 'password': PASSWORD}, headers=evil),
                     client.post('/api/auth/register', json={'username': 'carol', 'password': PASSWORD}, headers=evil),
                     client.post('/api/auth/logout', headers=evil)):
        assert response.status_code == 403 and response.json()['error']['code'] == 'cross_site'
    assert client.get('/api/projects').json() == {'projects': []}
    assert client.post('/api/projects', json={'name': 'x', 'state': {}}, headers={'Origin': 'http://testserver'}).status_code == 201


def test_demo_mode_switches_off_accounts_and_import(tmp_path, monkeypatch):
    monkeypatch.setenv('GRIDFORM_DEMO', '1')
    client = TestClient(create_app(tmp_path / 'demo.sqlite3'))
    off = {'error': {'code': 'accounts_off', 'message': 'Accounts are switched off in this demo.'}}
    for response in (client.post('/api/auth/register', json={'username': 'alice', 'password': PASSWORD}),
                     client.post('/api/auth/login', json={'username': 'alice', 'password': PASSWORD}),
                     client.get('/api/projects'), client.post('/api/projects', json={'name': 'x', 'state': {}}),
                     client.get('/api/projects/any'), client.put('/api/projects/any', json={'name': 'x'}),
                     client.delete('/api/projects/any')):
        assert response.status_code == 403 and response.json() == off
    assert client.get('/api/auth/me').json() == {'user': None, 'accounts': False}
    imported = client.post('/api/networks/import?filename=net.json', content=b'{}')
    assert imported.status_code == 403
    assert imported.json()['error']['message'] == 'Network import is switched off in this demo.'
    assert client.get('/api/health').status_code == 200


def test_parallel_wrong_logins_are_throttled(app):
    signed_up(app)
    clients = [TestClient(app) for _ in range(30)]
    start, codes = threading.Barrier(30), []

    def attempt(client):
        start.wait()
        codes.append(client.post('/api/auth/login', json={'username': 'alice', 'password': 'wrong password'}).status_code)

    threads = [threading.Thread(target=attempt, args=(client,)) for client in clients]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(codes) == 30 and set(codes) <= {401, 429}
    assert codes.count(401) <= 5 and codes.count(429) >= 25
    assert TestClient(app).post('/api/auth/login', json={'username': 'alice', 'password': PASSWORD}).status_code == 429


def test_successful_login_clears_failures(app):
    signed_up(app)
    client = TestClient(app)
    for _ in range(4):
        assert client.post('/api/auth/login', json={'username': 'alice', 'password': 'wrong password'}).status_code == 401
    assert client.post('/api/auth/login', json={'username': 'alice', 'password': PASSWORD}).status_code == 200
    with db(app) as conn:
        assert conn.execute('SELECT COUNT(*) FROM login_failures').fetchone()[0] == 0
    for _ in range(5):
        assert client.post('/api/auth/login', json={'username': 'alice', 'password': 'wrong password'}).status_code == 401
    assert client.post('/api/auth/login', json={'username': 'alice', 'password': PASSWORD}).status_code == 429


def test_unknown_users_are_throttled_like_known_ones(app):
    client = TestClient(app)
    for _ in range(5):
        assert client.post('/api/auth/login', json={'username': 'nobody', 'password': 'wrong password'}).status_code == 401
    assert client.post('/api/auth/login', json={'username': 'nobody', 'password': 'wrong password'}).status_code == 429


TOO_LARGE = {'error': {'code': 'too_large', 'message': 'The request is too large.'}}


def big_login():
    return json.dumps({'username': 'alice', 'password': 'x' * 2_000_000})


@pytest.mark.parametrize('demo', ['0', '1'])
def test_oversize_bodies_are_refused_before_the_handler(tmp_path, monkeypatch, demo):
    monkeypatch.setenv('GRIDFORM_DEMO', demo)
    client = TestClient(create_app(tmp_path / 'cap.sqlite3'))
    response = client.post('/api/auth/login', content=big_login(), headers={'Content-Type': 'application/json'})
    assert response.status_code == 413 and response.json() == TOO_LARGE


def asgi_post(app, path, chunks, headers=()):
    """Drive the ASGI app directly: the body arrives in chunks and with no Content-Length."""
    pending, sent, pulled = list(chunks), [], [0]

    async def receive():
        if not pending:
            return {'type': 'http.disconnect'}
        pulled[0] += 1
        body = pending.pop(0)
        return {'type': 'http.request', 'body': body, 'more_body': bool(pending)}

    async def send(message):
        sent.append(message)

    scope = {'type': 'http', 'asgi': {'version': '3.0'}, 'http_version': '1.1', 'method': 'POST', 'scheme': 'http',
             'path': path, 'raw_path': path.encode(), 'root_path': '', 'query_string': b'',
             'headers': [(b'host', b'testserver'), (b'content-type', b'application/json'), *headers],
             'client': ('127.0.0.1', 1), 'server': ('testserver', 80)}
    asyncio.run(app(scope, receive, send))
    start = next(m for m in sent if m['type'] == 'http.response.start')
    body = b''.join(m.get('body', b'') for m in sent if m['type'] == 'http.response.body')
    return start['status'], body, pulled[0]


def test_streamed_oversize_body_is_cut_off(app):
    data = big_login().encode()
    chunks = [data[i:i + 65536] for i in range(0, len(data), 65536)]
    for headers in ((), ((b'content-length', b'100'),)):
        status, body, pulled = asgi_post(app, '/api/auth/login', chunks, headers)
        assert status == 413 and json.loads(body) == TOO_LARGE
        assert pulled <= 1_000_000 // 65536 + 1 < len(chunks)
    status, _, _ = asgi_post(app, '/api/auth/login', [b'{"username":"alice",', b'"password":"wrong password"}'])
    assert status == 401


def test_uploads_keep_their_own_limits(app):
    client = TestClient(app)
    up = client.post('/api/batch?filename=r.csv', content=b'id,kind,bus,p_kw\nA,ev,5,11\nZ,ev,7,1\n')
    assert up.status_code == 200 and up.json()['order'] == ['A']
    big = client.post('/api/batch?filename=r.csv', content=b'x' * 2_000_000)
    assert big.status_code == 422 and big.json()['error']['code'] == 'invalid_file'
    assert client.post('/api/batch?filename=r.csv', content=b'x' * 7_000_000).status_code == 413


def test_unencodable_and_deeply_nested_states_are_invalid_input(app):
    client = signed_up(app)
    project_id = client.post('/api/projects', json={'name': 'p', 'state': {}}).json()['id']
    surrogate = '{"name":"p","state":{"v":"\\ud800"}}'
    nested = ['{"name":"p","state":{"v":' + '[' * depth + ']' * depth + '}}' for depth in (100, 2000, 100_000)]
    for body in (surrogate, *nested):
        for response in (client.post('/api/projects', content=body, headers={'Content-Type': 'application/json'}),
                         client.put(f'/api/projects/{project_id}', content=body, headers={'Content-Type': 'application/json'})):
            assert response.status_code == 422 and response.json()['error']['code'] == 'invalid_input'
    assert client.get(f'/api/projects/{project_id}').json()['state'] == {}
    deep_enough = {'v': [[[[[[[[{'x': 1}]]]]]]]]}
    assert client.put(f'/api/projects/{project_id}', json={'state': deep_enough}).json()['state'] == deep_enough


def test_project_writes_check_the_origin(app):
    client = signed_up(app)
    project_id = client.post('/api/projects', json={'name': 'Mine', 'state': STATE}).json()['id']
    evil = {'Origin': 'https://evil.example'}
    for response in (client.put(f'/api/projects/{project_id}', json={'name': 'Taken'}, headers=evil),
                     client.delete(f'/api/projects/{project_id}', headers=evil)):
        assert response.status_code == 403 and response.json()['error']['code'] == 'cross_site'
    assert client.get(f'/api/projects/{project_id}').json()['name'] == 'Mine'
    assert 'origin' not in client.headers
    assert client.put(f'/api/projects/{project_id}', json={'name': 'Renamed'}).json()['name'] == 'Renamed'
    assert client.delete(f'/api/projects/{project_id}').status_code == 204


def test_login_closes_the_previous_session(app):
    client = signed_up(app)
    old = client.cookies['gridform_session']
    assert client.post('/api/auth/login', json={'username': 'alice', 'password': PASSWORD}).status_code == 200
    assert client.cookies['gridform_session'] != old
    assert client.get('/api/auth/me').json()['user'] == {'username': 'alice'}
    replay = TestClient(app, cookies={'gridform_session': old})
    assert replay.get('/api/auth/me').json()['user'] is None
    assert replay.get('/api/projects').status_code == 401


def test_at_most_two_password_hashes_run_at_once(app, monkeypatch):
    from gridform import accounts
    real, running, peak, guard = accounts.hashlib.scrypt, [0], [0], threading.Lock()

    def tracked(*args, **kwargs):
        with guard:
            running[0] += 1
            peak[0] = max(peak[0], running[0])
        try:
            return real(*args, **kwargs)
        finally:
            with guard:
                running[0] -= 1

    monkeypatch.setattr(accounts.hashlib, 'scrypt', tracked)
    start = threading.Barrier(12)

    def attempt(i):
        start.wait()
        TestClient(app).post('/api/auth/login', json={'username': f'user{i}', 'password': 'wrong password'})

    threads = [threading.Thread(target=attempt, args=(i,)) for i in range(12)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert peak[0] == 2
