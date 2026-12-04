"""Validation evidence must belong to the inputs and environment that produced it."""
import json
from copy import deepcopy
from unittest.mock import Mock

import pytest
from gridform import validation


@pytest.fixture
def evidence(tmp_path, monkeypatch):
    context = validation._context()
    result = {"context": context, "networks": [{"network": "sample", "checks": [{"pass": True}]}]}
    path = tmp_path / 'validation.json'
    monkeypatch.setattr(validation, '_FILE', path)
    monkeypatch.setattr(validation, '_context', lambda: deepcopy(context))
    compute = Mock(side_effect=lambda: deepcopy(result))
    monkeypatch.setattr(validation, 'compute', compute)
    validation._fresh.cache_clear()
    yield path, context, result, compute
    validation._fresh.cache_clear()


def test_matching_packaged_evidence_is_reused(evidence):
    path, _, result, compute = evidence
    path.write_text(json.dumps(result))
    assert validation.validation()['calculated'] == 'shipped with this version'
    compute.assert_not_called()


@pytest.mark.parametrize('change', ['python', 'numpy', 'source', 'model', 'profile', 'equipment', 'hosting'])
def test_changed_context_never_reuses_old_evidence(evidence, change):
    path, context, result, compute = evidence
    path.write_text(json.dumps(result))
    if change in ('python', 'numpy'):
        context['runtime'][change] += '-changed'
    elif change == 'source':
        context['sources']['engine.py'] = 'changed'
    elif change == 'model':
        context['models']['five_house_v1'] = 'changed'
    elif change == 'profile':
        context['profiles']['five_house_v1']['limits']['v_min_pu'] = .96
    elif change == 'hosting':
        context['hosting']['hosting_simbench_rural3.json'] = 'changed'
    else:
        context['equipment'] = 'changed'
    result['context'] = deepcopy(context)
    assert validation.validation()['calculated'] == 'just now'
    compute.assert_called_once()


@pytest.mark.parametrize('content', ['not JSON', '{}', '[]'])
def test_missing_or_legacy_context_requires_calculation(evidence, content):
    path, _, _, compute = evidence
    path.write_text(content)
    assert validation.validation()['calculated'] == 'just now'
    compute.assert_called_once()


def test_calculated_evidence_is_reused_without_sharing_mutable_results(evidence):
    _, _, _, compute = evidence
    first = validation.validation()
    first['networks'][0]['checks'][0]['pass'] = False
    assert validation.validation()['networks'][0]['checks'][0]['pass'] is True
    compute.assert_called_once()
    validation.validation(recompute=True)
    assert compute.call_count == 2


def test_calculation_error_is_not_cached_as_evidence(evidence):
    _, _, _, compute = evidence
    compute.side_effect = ValueError('calculation failed')
    with pytest.raises(ValueError, match='calculation failed'):
        validation.validation()
    with pytest.raises(ValueError, match='calculation failed'):
        validation.validation()
    assert compute.call_count == 2


def test_runtime_changes_keep_execution_hashes_distinct(monkeypatch):
    from gridform import engine
    from gridform.models import StudyInput

    study = StudyInput(request={"kind": "ev", "bus_id": "house_5", "p_kw": 11})
    first = engine.assess(study)
    before = validation._context()
    monkeypatch.setattr(validation.platform, 'python_version', lambda: '3.12.different')
    after = validation._context()
    second = engine.assess(study)
    assert before != after
    assert first['provenance']['study_hash'] != second['provenance']['study_hash']
    assert first['cases'] == second['cases']
