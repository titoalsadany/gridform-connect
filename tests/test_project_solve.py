"""Solving a grid project's open requests together, and using a plan as one new version."""
from copy import deepcopy
import threading
import time

import pytest

from gridform import health, planner, project_solve
from gridform.projects import ProjectState, Repair
from gridform.models import Measure
from test_grid_projects import app, created, signed_up  # noqa: F401  (app is a fixture)

CITY = 'simbench_urban6_v1'
# Six chargers at the end of feeder 3 of the city today: together they overload line_17 (about 100.5 %).
ASKED = [(29, 22), (30, 11), (31, 22), (32, 11), (33, 22), (34, 22)]
REQUESTS = [{'id': f'EV-{home}', 'kind': 'ev', 'bus_id': f'home_{home}', 'p_kw': kw, 'q_kvar': 0} for home, kw in ASKED]
STEPS = [{'n': 0, 'kind': 'original', 'title': 'Original grid', 'note': ''},
         {'n': 1, 'kind': 'requests', 'title': '6 requests added', 'note': ''}]


def city(**changes):
    return {'network_id': CITY, 'assumption': 'default', 'repairs': [], 'requests': REQUESTS, 'decisions': {},
            'steps': STEPS, 'finalized': False, **changes}


STATE = ProjectState.model_validate(city())


@pytest.fixture(scope='module')
def solved():
    return project_solve.solve_all(STATE)


def check(state):
    return health.grid_check(state.network_id, state.assumption, [r.measure.model_dump(mode='json') for r in state.repairs],
                             [r.model_dump(mode='json') for r in state.requests],
                             {rid: d.model_dump(mode='json') for rid, d in state.decisions.items()})


def test_the_case_has_new_cable_overloads():
    before = check(STATE)
    assert not before['holds_new']
    assert any(p['status'] == 'new' and p['kind'] == 'line_loading' for p in before['problems'])


def test_a_full_service_plan_holds_and_its_cost_lines_add_up(solved):
    assert solved['feasible']
    plans = solved['full_service']
    assert plans and all(p['holds'] and p['after']['holds_new'] and p['group'] == 'full_service' for p in plans)
    for plan in plans:
        assert plan['kw_not_delivered'] == 0
        assert {d['key'] for d in plan['decisions'].values()} == {'as_is'}
        assert plan['total_eur'] == pytest.approx(sum(row['eur'] for row in plan['cost_lines']), abs=0.01)
        assert plan['total_eur'] == pytest.approx(sum(m['cost_eur'] for m in plan['measures']), abs=0.01)
        assert set(plan['after']['summary']) == {'vmin', 'max_line_loading', 'transformer_loading'}
    assert [p['total_eur'] for p in plans] == sorted(p['total_eur'] for p in plans)
    after = check(project_solve.apply_plan(STATE, plans[0]))
    assert after['holds_new']


def test_flexible_plans_deliver_less_and_are_not_full_service(solved):
    assert solved['flexible']
    full_kw = [{rid: d['delivered_kw'] for rid, d in p['decisions'].items()} for p in solved['full_service']]
    for plan in solved['flexible']:
        assert plan['group'] == 'flexible' and plan['holds'] and plan['kw_not_delivered'] > 0
        assert {rid: d['delivered_kw'] for rid, d in plan['decisions'].items()} not in full_kw
        delivered = sum(d['delivered_kw'] for d in plan['decisions'].values())
        assert plan['kw_not_delivered'] == pytest.approx(sum(kw for _, kw in ASKED) - delivered, abs=1e-3)
    assert [p['total_eur'] for p in solved['flexible']] == sorted(p['total_eur'] for p in solved['flexible'])


def test_decided_requests_go_in_as_existing_at_their_decided_power(monkeypatch):
    decided = {'EV-29': {'key': 'as_is'}, 'EV-30': {'key': 'limit_power', 'kw': 7.4}, 'EV-31': {'key': 'dim_14a'},
               'EV-32': {'key': 'reject'}}
    repairs = [{'measure': {'kind': 'tap_step', 'steps': -1}, 'reason': 'grid', 'cost_eur': 300.0}]
    state = ProjectState.model_validate(city(decisions=decided, repairs=repairs))
    seen = {}

    class Stop(Exception):
        pass

    def spy(network_id, requests, **kwargs):
        seen.update(kwargs, requests=requests)
        raise Stop
    monkeypatch.setattr(planner, 'solve', spy)
    with pytest.raises(Stop):
        project_solve.solve_state(state, 'full_power')
    assert [(d.bus_id, d.p_kw) for d in seen['existing']] == [('home_29', 22), ('home_30', 7.4), ('home_31', 4.2)]
    assert [r['id'] for r in seen['requests']] == ['EV-33', 'EV-34']
    assert [m.model_dump(mode='json', exclude_none=True) for m in seen['applied']] == [repairs[0]['measure']]
    assert seen['sweep'] == health.load_sweep(CITY, 'default')


def test_refuses_nothing_or_too_much_to_solve():
    every = {r['id']: {'key': 'as_is'} for r in REQUESTS}
    with pytest.raises(ValueError, match='nothing to solve'):
        project_solve.solve_state(ProjectState.model_validate(city(decisions=every)), 'full_power')
    many = [{'id': f'EV-{n}', 'kind': 'ev', 'bus_id': f'home_{n}', 'p_kw': 11, 'q_kvar': 0} for n in range(1, 14)]
    with pytest.raises(ValueError, match='Solve at most 12 new requests at a time'):
        project_solve.solve_state(ProjectState.model_validate(city(requests=many)), 'full_power')


# The API: the job machinery is real; the calculation is the module's solve, so it runs once.

@pytest.fixture
def project(app, solved, monkeypatch):  # noqa: F811
    monkeypatch.setattr(project_solve, 'solve_all', lambda state, progress=None, lock=None, reopen=(): deepcopy(solved))
    client = signed_up(app)
    project_id = created(client, name='City feeder 3', network_id=CITY, assumption='default')['project']['id']
    saved = client.post(f'/api/grid-projects/{project_id}/versions', json={'base': 0, 'note': 'Requests', 'state': city()})
    assert saved.status_code == 201, saved.text
    return client, project_id


def finished(client, project_id, job, polls=400):
    for _ in range(polls):
        out = client.get(f'/api/grid-projects/{project_id}/solve/{job}').json()
        if out['state'] not in ('queued', 'running'):
            return out
        time.sleep(0.025)
    raise AssertionError('The solve job did not finish')


def solve(client, project_id, version=1):
    response = client.post(f'/api/grid-projects/{project_id}/solve', json={'version': version})
    assert response.status_code == 202, response.text
    return finished(client, project_id, response.json()['job']) | {'job': response.json()['job']}


def test_using_a_plan_is_one_version_and_undo_removes_it(project, solved):
    client, project_id = project
    job = solve(client, project_id)
    assert job['state'] == 'done' and job['version'] == 1 and job['input_hash'] == project_solve.input_hash(STATE)
    assert job['result'] == solved and set(job['progress']) == {'policy', 'phase', 'runs', 'limit'}
    plan = solved['full_service'][0]
    used = client.post(f'/api/grid-projects/{project_id}/apply-plan',
                       json={'job': job['job'], 'plan': 0, 'group': 'full_service', 'base': 1})
    assert used.status_code == 201, used.text
    detail = used.json()
    assert [v['n'] for v in detail['versions']] == [0, 1, 2]
    state = detail['state']
    assert [r['measure'] for r in state['repairs']] == [m['measure'] for m in plan['measures']]
    assert all(r['reason'] == 'requests' and r['for_request'] in plan['decisions'] for r in state['repairs'])
    assert state['decisions'] == {rid: {'key': 'as_is', 'kw': None} for rid in plan['decisions']}
    assert len(state['steps']) == len(STEPS) + 1 and state['steps'][-1]['kind'] == 'plan'
    assert state['steps'][-1]['title'].startswith('Plan used: ')
    undone = client.post(f'/api/grid-projects/{project_id}/restore/1?base=2')
    assert undone.status_code == 201
    assert undone.json()['state'] == client.get(f'/api/grid-projects/{project_id}/versions/1').json()['state']
    assert undone.json()['state']['repairs'] == [] and undone.json()['state']['decisions'] == {}


def test_a_changed_request_makes_the_result_stale(project):
    client, project_id = project
    job = solve(client, project_id)
    changed = city(requests=[{**REQUESTS[0], 'p_kw': 11}, *REQUESTS[1:]])
    assert client.post(f'/api/grid-projects/{project_id}/versions',
                       json={'base': 1, 'note': 'EV-29 asks for 11 kW', 'state': changed}).status_code == 201
    stale = client.post(f'/api/grid-projects/{project_id}/apply-plan',
                        json={'job': job['job'], 'plan': 0, 'group': 'full_service', 'base': 2})
    assert stale.status_code == 409 and stale.json()['error']['code'] == 'stale_result'
    assert client.get(f'/api/grid-projects/{project_id}').json()['project']['version'] == 2


def test_a_new_step_alone_keeps_the_result_usable(project):
    client, project_id = project
    job = solve(client, project_id)
    noted = city(steps=[*STEPS, {'n': 2, 'kind': 'decision', 'title': 'Looked at the map', 'note': ''}])
    assert client.post(f'/api/grid-projects/{project_id}/versions',
                       json={'base': 1, 'note': 'Note', 'state': noted}).status_code == 201
    used = client.post(f'/api/grid-projects/{project_id}/apply-plan',
                       json={'job': job['job'], 'plan': 0, 'group': 'full_service', 'base': 2})
    assert used.status_code == 201, used.text


def test_solve_refuses_an_old_version_a_finalized_project_and_nothing_to_solve(app):  # noqa: F811
    client = signed_up(app)
    project_id = created(client, name='City', network_id=CITY, assumption='default')['project']['id']
    nothing = client.post(f'/api/grid-projects/{project_id}/solve', json={'version': 0})
    assert nothing.status_code == 422 and 'nothing to solve' in nothing.json()['error']['message']
    assert client.post(f'/api/grid-projects/{project_id}/versions',
                       json={'base': 0, 'note': 'Requests', 'state': city()}).status_code == 201
    old = client.post(f'/api/grid-projects/{project_id}/solve', json={'version': 0})
    assert old.status_code == 409 and old.json()['error']['code'] == 'stale_version'
    # Finalizing needs a final check that holds: every request rejected.
    final = city(finalized=True, decisions={r['id']: {'key': 'reject'} for r in REQUESTS},
                 steps=[*STEPS, {'n': 2, 'kind': 'final', 'title': 'Final', 'note': ''}])
    assert client.post(f'/api/grid-projects/{project_id}/versions',
                       json={'base': 1, 'note': 'Final', 'state': final}).status_code == 201
    done = client.post(f'/api/grid-projects/{project_id}/solve', json={'version': 2})
    assert done.status_code == 409 and done.json()['error']['code'] == 'finalized'


def test_a_cancelled_job_keeps_no_result_and_an_unknown_job_reads_as_restarted(app, monkeypatch):  # noqa: F811
    release, entered = threading.Event(), threading.Event()

    def slow(state, progress=None, lock=None, reopen=()):
        entered.set()
        release.wait(10)
        return {'feasible': False, 'tried': [], 'tested': 0}
    monkeypatch.setattr(project_solve, 'solve_all', slow)
    client = signed_up(app)
    project_id = created(client, name='City', network_id=CITY, assumption='default')['project']['id']
    client.post(f'/api/grid-projects/{project_id}/versions', json={'base': 0, 'note': 'Requests', 'state': city()})
    job = client.post(f'/api/grid-projects/{project_id}/solve', json={'version': 1}).json()['job']
    assert entered.wait(10)
    assert client.delete(f'/api/grid-projects/{project_id}/solve/{job}').json()['state'] == 'cancelled'
    release.set()
    app.state.solve_jobs.worker.submit(lambda: None).result(10)   # the worker has finished the job
    out = client.get(f'/api/grid-projects/{project_id}/solve/{job}').json()
    assert out['state'] == 'cancelled' and 'result' not in out
    used = client.post(f'/api/grid-projects/{project_id}/apply-plan',
                       json={'job': job, 'plan': 0, 'group': 'full_service', 'base': 1})
    assert used.status_code == 409 and used.json()['error']['code'] == 'job_not_done'
    lost = client.get(f'/api/grid-projects/{project_id}/solve/{"0" * 32}').json()
    assert lost['state'] == 'failed' and lost['error'] == project_solve.RESTARTED


# Reopening decided requests, shared engine runs between the policies, honest progress.

def test_both_policies_share_one_run_cache(monkeypatch):
    caches = []

    def spy(state, policy, progress=None, reopen=(), cache=None):
        caches.append(cache)
        return {'group': project_solve.GROUPS[policy], 'policy': policy, 'plans': [], 'not_holding': [], 'tested': 0,
                'search': None}
    monkeypatch.setattr(project_solve, 'solve_state', spy)
    project_solve.solve_all(STATE)
    assert len(caches) == 2 and caches[0] is caches[1] and isinstance(caches[0], dict)


def test_a_reopened_request_is_solved_not_existing():
    every = {r['id']: {'key': 'as_is'} for r in REQUESTS}
    state = ProjectState.model_validate(city(decisions=every))
    existing, open_ = project_solve._open(state, ['EV-34', 'EV-34'])
    assert [r['id'] for r in open_] == ['EV-34'] and [d.bus_id for d in existing] == [f'home_{h}' for h in range(29, 34)]
    with pytest.raises(ValueError, match='nothing to solve'):
        project_solve._open(state)
    with pytest.raises(ValueError, match='EV-99'):
        project_solve._open(state, ['EV-99'])


def test_reopening_gets_out_of_a_dead_end_and_the_plan_overwrites_the_decisions(app, monkeypatch):  # noqa: F811
    every = {r['id']: {'key': 'as_is'} for r in REQUESTS}
    stuck = city(decisions=every, steps=[*STEPS, {'n': 2, 'kind': 'decision', 'title': 'All as requested', 'note': ''}])
    assert not check(ProjectState.model_validate(stuck))['holds_new']      # a new problem, yet every request decided
    seen = []
    real = project_solve.solve_all

    def recording(state, progress=None, lock=None, reopen=()):
        return real(state, lambda *payload: (seen.append(payload), progress(*payload)), lock, reopen)
    monkeypatch.setattr(project_solve, 'solve_all', recording)
    client = signed_up(app)
    project_id = created(client, name='City', network_id=CITY, assumption='default')['project']['id']
    assert client.post(f'/api/grid-projects/{project_id}/versions',
                       json={'base': 0, 'note': 'Decided', 'state': stuck}).status_code == 201
    url = f'/api/grid-projects/{project_id}/solve'
    refused = client.post(url, json={'version': 1})
    assert refused.status_code == 422 and refused.json()['error']['code'] == 'cannot_solve'
    unknown = client.post(url, json={'version': 1, 'reopen': ['EV-99']})
    assert unknown.status_code == 422 and unknown.json()['error']['code'] == 'cannot_solve'
    too_many = client.post(url, json={'version': 1, 'reopen': [f'EV-{n}' for n in range(planner.MAX_REQUESTS + 1)]})
    assert too_many.status_code == 422
    started = client.post(url, json={'version': 1, 'reopen': ['EV-34']})
    assert started.status_code == 202, started.text
    job = started.json()['job']
    done = finished(client, project_id, job, polls=6000)       # a real solve: about a minute
    assert done['state'] == 'done' and done['result']['feasible'] and done['result']['flexible']
    assert app.state.solve_jobs.jobs[job]['reopen'] == ['EV-34']
    assert set(done['progress']) == {'policy', 'phase', 'runs', 'limit'}
    # Progress: both policies, the three phases in order, runs counted within a phase, the walk without a limit.
    assert {p[0] for p in seen} == {'full_power', 'allow_limits'}
    assert {p[1] for p in seen} == {'one_by_one', 'search', 'checking_plans'}
    for policy in ('full_power', 'allow_limits'):
        phases = [p[1] for p in seen if p[0] == policy]
        assert phases == sorted(phases, key=['one_by_one', 'search', 'checking_plans'].index)
        for phase in ('one_by_one', 'search', 'checking_plans'):
            runs = [p[2] for p in seen if p[0] == policy and p[1] == phase]
            assert runs == list(range(1, len(runs) + 1))
    assert {p[3] for p in seen if p[1] == 'one_by_one'} == {None}
    assert {p[3] for p in seen if p[1] == 'search'} == {planner.MAX_EVALUATIONS}
    # Using a flexible plan overwrites the decision of the reopened request and leaves the others.
    used = client.post(f'/api/grid-projects/{project_id}/apply-plan',
                       json={'job': job, 'plan': 0, 'group': 'flexible', 'base': 1})
    assert used.status_code == 201, used.text
    new = used.json()['state']['decisions']
    assert new['EV-34']['key'] != 'as_is' and {k: v['key'] for k, v in new.items() if k != 'EV-34'} == \
        {r['id']: 'as_is' for r in REQUESTS[:-1]}
    # A repair added for a reopened request stays when a plan is used.
    tap = Measure(kind='tap_step', steps=-1)
    state = ProjectState.model_validate(stuck)
    state = state.model_copy(update={'repairs': (Repair(measure=tap, reason='requests', cost_eur=300.0, for_request='EV-34'),)})
    kept = project_solve.apply_plan(state, done['result']['flexible'][0])
    assert any(r.for_request == 'EV-34' and r.measure == tap for r in kept.repairs)


def test_tap_label_uses_the_wording_of_the_plan_card():
    assert project_solve._label(Measure(kind='tap_step', steps=-1)) == 'transformer tap 1 step up (raises voltages)'
    assert project_solve._label(Measure(kind='tap_step', steps=2)) == 'transformer tap 2 step down (lowers voltages)'
