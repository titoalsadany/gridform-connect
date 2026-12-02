"""A solve on a project that already has repairs: every offered plan holds once it is used, and none buys again a
measure the grid already has. Losses before and after a plan."""
import pytest

from gridform import project_solve, reinforce
from gridform.models import ConnectionRequest
from gridform.network import build_network
from gridform.projects import ProjectState
from test_project_solve import STATE, check

CABLE = {'kind': 'parallel_cable', 'to_bus': 'house_5'}
# The reviewer's case: the project already runs a second cable to house_5, and a 30 kW charger there is undecided.
REPAIRED = ProjectState.model_validate({
    'network_id': 'five_house_v1', 'assumption': 'default',
    'repairs': [{'measure': CABLE, 'reason': 'grid', 'cost_eur': 12000.0}],
    'requests': [{'id': 'EV-5', 'kind': 'ev', 'bus_id': 'house_5', 'p_kw': 30, 'q_kvar': 0}],
    'decisions': {}, 'steps': [{'n': 0, 'kind': 'original', 'title': 'Original grid', 'note': ''}], 'finalized': False})


def offered(result):
    return result.get('full_service', []) + result.get('flexible', [])


@pytest.fixture(scope='module')
def repaired():
    return project_solve.solve_all(REPAIRED)


def test_every_offered_plan_holds_after_it_is_used_and_buys_no_existing_repair(repaired):
    plans = offered(repaired)
    assert plans, repaired
    have = [r.measure.model_dump(mode='json') for r in REPAIRED.repairs]
    for plan in plans:
        assert not [m for m in plan['measures'] if m['measure'] in have], plan['label']
        assert plan['total_eur'] == pytest.approx(sum(m['cost_eur'] for m in plan['measures']), abs=0.01)
        used = project_solve.apply_plan(REPAIRED, plan)
        assert len(used.repairs) == len(REPAIRED.repairs) + len(plan['measures'])
        after = check(used)
        assert after['holds_new'], (plan['label'], after['problems'][:2])
        assert after['study_hash'] == plan['after']['study_hash']


def test_a_plan_that_repeats_a_repair_neither_costs_nor_checks_it_twice():
    items = [(r.id, ConnectionRequest.model_validate(r.model_dump(exclude={'id'}))) for r in REPAIRED.requests]
    plan = project_solve._plan(REPAIRED, 'full_power', 'test', [CABLE], {'EV-5': {'key': 'as_requested', 'delivered_kw': 30}},
                               items, build_network(REPAIRED.network_id), reinforce.checked_costs())
    assert plan['measures'] == [] and plan['total_eur'] == 0 and plan['cost_lines'] == []
    # Checked as used: the grid keeps its two cables, and 30 kW at house_5 does not hold on them.
    assert not plan['holds'] and plan['after']['study_hash'] == check(project_solve.apply_plan(REPAIRED, plan))['study_hash']


def test_losses_before_and_after_a_plan():
    city = project_solve.solve_all(STATE)
    plans = offered(city)
    assert plans and all(p['after']['loss_kw'] > 0 and p['before_loss_kw'] > 0 for p in plans)
    # The city's cheapest plans move the tap, so the cable plan is built directly: a second cable to the end of
    # feeder 3, every charger at its requested power. Less resistance on the route, so less loss.
    items = [(r.id, ConnectionRequest.model_validate(r.model_dump(exclude={'id'}))) for r in STATE.requests]
    cable = {'kind': 'parallel_cable', 'to_bus': 'home_34'}
    plan = project_solve._plan(STATE, 'full_power', 'test', [cable],
                               {rid: {'key': 'as_requested', 'delivered_kw': r.p_kw} for rid, r in items},
                               items, build_network(STATE.network_id), reinforce.checked_costs(),
                               project_solve._current_losses(STATE))
    assert plan['after'] is not None and 0 < plan['after']['loss_kw'] < plan['before_loss_kw']
    assert plan['before_loss_kw'] == plans[0]['before_loss_kw']
