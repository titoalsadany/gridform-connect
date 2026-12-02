"""One-page PDF report: page count, recalculated verdict and binding value, both languages, the endpoint."""
import io
import re

import pdfplumber
import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

from gridform import engine, report_pdf, shortcircuit
from gridform.api import create_app
from gridform.models import ConnectionRequest, StudyInput, StudyLimits, UncertaintySweep
from gridform.network import VILLAGE_ID, study_profile
from gridform.report_pdf import VERDICT

FIT = ConnectionRequest(kind="ev", bus_id="home_1", p_kw=11)
FAIL = ConnectionRequest(kind="ev", bus_id="home_24", p_kw=22)
PV = ConnectionRequest(kind="pv", bus_id="home_24", p_kw=10)
SINGLE = ConnectionRequest(kind="ev", bus_id="home_24", p_kw=4.6)
CASES = {"fit": (FIT, 3), "fail": (FAIL, 3), "pv": (PV, 3), "single": (SINGLE, 1)}
APPLICANT = ("Stadtwerke <b>& Partner GmbH, Müllerstraße " + "x" * 80)[:80]
_built = {}


def pdf(name, lang, **extra):
    key = (name, lang, tuple(sorted(extra)))
    if key not in _built:
        request, phases = CASES[name]
        _built[key] = report_pdf.build(VILLAGE_ID, request, phases=phases, lang=lang, **extra)
    return _built[key]


def text(data):
    with pdfplumber.open(io.BytesIO(data)) as doc:
        return " ".join(" ".join(page.extract_text() for page in doc.pages).split())     # line breaks are layout


def assessed(request):
    profile = study_profile(VILLAGE_ID)
    result = engine.assess(StudyInput(network_id=VILLAGE_ID, request=request, limits=StudyLimits(**profile["limits"]),
                                      uncertainty=UncertaintySweep(**profile["sweep"])))
    relevant = "high_demand" if request.kind == "ev" else "high_generation"
    binding = min((c["proposed"]["controlling_constraint"] for c in result["cases"] if c["scenario"] == relevant),
                  key=lambda c: c["normalized_margin"])
    return result, binding


@pytest.mark.parametrize("lang", ["en", "de"])
@pytest.mark.parametrize("name", list(CASES))
def test_one_page_with_recalculated_verdict_hash_and_binding_value(name, lang):
    data = pdf(name, lang)
    assert data.startswith(b"%PDF")
    assert len(PdfReader(io.BytesIO(data)).pages) == 1
    result, binding = assessed(CASES[name][0])
    words = report_pdf.TEXT[lang]["words"]
    content = text(data)
    assert words[result["summary"]["robustness"]] in content
    assert result["provenance"]["study_hash"][:8] in content
    value = f"{binding['value']:.4f}" if binding["unit"] == "pu" else f"{binding['value']:.1f}"
    assert (value.replace(".", ",") if lang == "de" else value) in content


def test_failing_charger_at_far_home_is_not_a_fit():
    result, binding = assessed(FAIL)
    assert result["summary"]["robustness"] != "within_limits_all_samples" and binding["margin"] < 0
    content = text(pdf("fail", "en"))
    assert VERDICT[result["summary"]["robustness"]] in content
    assert "Limit the device to" in content


def test_german_report_uses_german_terms_and_decimal_comma():
    result, _ = assessed(FAIL)
    content = text(pdf("fail", "de"))
    assert "Vorläufige Netzanschlussprüfung" in content
    assert "Annahmen (englisch)" in content
    assert re.search(r"\d,\d", content)
    assert VERDICT[result["summary"]["robustness"]] not in content
    assert "Keine verbindliche Auskunft eines Netzbetreibers." in content


def test_three_percent_rule_only_for_pv_and_phase_rows_only_single_phase():
    pv, ev, single = text(pdf("pv", "en")), text(pdf("fail", "en")), text(pdf("single", "en"))
    assert "3 % rule" in pv and "3 % rule" not in ev
    assert "4.6 kVA" in single and "4.6 kVA" not in ev
    assert "Voltage unbalance" in single and "Voltage unbalance" not in pv
    for content in (pv, ev, single):
        assert "Feeder fuse" in content and "Station switchgear" in content
        assert "Not a binding statement by a grid operator." in content


def test_short_circuit_rows_only_counted_checks_and_check_word_for_assumed_fuses():
    sc = shortcircuit.check(VILLAGE_ID, FIT)
    assert sc["status"] == "check" and [k["key"] for k in sc["checks"] if not k["counts"]] == ["feeder_reach"]
    de = text(pdf("fit", "de"))
    assert "zulässig" in de and "Prüfung erforderlich" in de         # verdict fits; the assumed feeder fuse asks for a check
    assert "Abgangssicherung 125 A (angenommen) trägt die Last" in de
    en = text(pdf("fit", "en"))
    assert "Does not fit" not in en
    assert "(information)" not in en and "trips on a fault at home_1" in en


def test_long_applicant_and_fifty_earlier_requests_stay_on_one_page_and_escaped():
    existing = tuple(ConnectionRequest(kind="pv", bus_id=f"home_{i % 20 + 1}", p_kw=0.5) for i in range(50))
    request = ConnectionRequest(kind="pv", bus_id="home_24", p_kw=10)
    data = report_pdf.build(VILLAGE_ID, request, existing=existing, phases=1, reference="R" * 40, applicant=APPLICANT)
    assert data.startswith(b"%PDF") and len(PdfReader(io.BytesIO(data)).pages) == 1
    content = text(data)
    assert "Stadtwerke <b>& Partner" in content
    assert "50 included" in content


def test_endpoint_returns_pdf_and_rejects_unknown_language(tmp_path):
    client = TestClient(create_app(tmp_path / "studies.sqlite3"))
    body = {"network_id": VILLAGE_ID, "request": FIT.model_dump(), "lang": "de", "reference": "NA-1", "applicant": "A <b>&"}
    response = client.post("/api/report/pdf", json=body)
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert 'filename="gridform-home_1-ev-11kW-de.pdf"' in response.headers["content-disposition"]
    assert len(PdfReader(io.BytesIO(response.content)).pages) == 1
    assert client.post("/api/report/pdf", json={**body, "lang": "fr"}).status_code == 422
    assert client.post("/api/report/pdf", json={**body, "applicant": "x" * 81}).status_code == 422
    assert client.post("/api/report/pdf", json={**body, "phases": 2}).status_code == 422
