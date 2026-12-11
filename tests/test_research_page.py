import importlib.util
import json
from pathlib import Path
import pytest

ROOT = Path(__file__).parents[1]
spec = importlib.util.spec_from_file_location('research_page', ROOT / 'scripts/build_research_page.py')
page = importlib.util.module_from_spec(spec)
spec.loader.exec_module(page)


def test_published_pages_are_exactly_regenerable():
    for name, html in page.render().items():
        assert (ROOT / 'docs' / name).read_text(encoding='utf-8') == html
        assert (ROOT / 'src/gridform/web' / name).read_text(encoding='utf-8') == html
        assert '<script' not in html and 'fetch(' not in html
        assert 'PowerFactory 15' not in html


def test_network_extrema_visible_and_technical_hashes_hidden():
    html = page.render()['research-evidence.html']
    for row in json.loads((ROOT / 'evidence/simbench-baseline-research.json').read_text(encoding='utf-8')):
        assert row['study_hash'] not in html
        assert row['network_id'] in html
        for key in ('minimum_voltage_pu', 'maximum_voltage_pu'):
            assert f"{row[key]:.4f}" in html
        assert f"{row['maximum_transformer_loading_percent']:.1f}" in html
    assert 'Pending, not passed' in html and 'does not prove' in html


def test_missing_external_record_prevents_publication(tmp_path):
    evidence = tmp_path / 'evidence'
    evidence.mkdir()
    (evidence / 'simbench-baseline-research.json').write_bytes((ROOT / 'evidence/simbench-baseline-research.json').read_bytes())
    with pytest.raises(FileNotFoundError):
        page.render(tmp_path)


def test_changed_evidence_changes_generated_content(tmp_path):
    evidence = tmp_path / 'evidence'
    evidence.mkdir()
    for name in ('simbench-baseline-research.json', 'powerfactory-phase4-user-results.md', 'matched-project-research.json'):
        (evidence / name).write_bytes((ROOT / 'evidence' / name).read_bytes())
    rows = json.loads((evidence / 'simbench-baseline-research.json').read_text(encoding='utf-8'))
    rows[0]['minimum_voltage_pu'] = .876543
    (evidence / 'simbench-baseline-research.json').write_text(json.dumps(rows), encoding='utf-8')
    assert '0.8765' in page.render(tmp_path)['research-evidence.html']


def test_every_matched_state_is_traceable_and_service_reductions_visible():
    html = page.render()['research-evidence.html']
    for row in json.loads((ROOT / 'evidence/matched-project-research.json').read_text(encoding='utf-8')):
        assert row['study']['provenance']['study_hash'] not in html
        assert row['label'] in html
    assert '158.2 / 140.4' in html and '95 / 65' in html
    assert 'reduced service' in html


def test_research_evidence_ignores_windows_default_encoding(monkeypatch):
    read_text = Path.read_text

    def windows_read(path, encoding=None, errors=None):
        return read_text(path, encoding=encoding or 'cp1252', errors=errors)

    monkeypatch.setattr(Path, 'read_text', windows_read)
    for name, html in page.render().items():
        assert (ROOT / 'docs' / name).read_bytes().decode('utf-8') == html
        assert (ROOT / 'src/gridform/web' / name).read_bytes().decode('utf-8') == html
