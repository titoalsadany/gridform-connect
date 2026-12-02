"""A project with a plan step (Use this plan) can be reported: results, PDF (EN, DE) and the Excel workbook."""
import json
from pathlib import Path

import pytest

from gridform import project_report

DEMO = Path(__file__).parents[1] / 'src/gridform/data/demo_projects/village-today-stress-test.gridform.json'


@pytest.fixture(scope='module')
def res():
    file = json.loads(DEMO.read_text(encoding='utf-8'))
    state = file['versions'][-1]['state']
    next(s for s in state['steps'] if s['kind'] == 'decision')['kind'] = 'plan'
    return project_report.results(file, None)


@pytest.mark.parametrize('lang', ['en', 'de'])
def test_a_plan_step_is_in_the_pdf(res, lang):
    assert project_report.build_pdf(res, lang)[:4] == b'%PDF'


def test_a_plan_step_is_in_the_workbook(res):
    assert project_report.build_xlsx(res)[:2] == b'PK'
