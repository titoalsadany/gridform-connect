"""Area report PDF: every request, the total and the saving appear, in both languages; the capped wording; the endpoint."""
import copy
import io

import pdfplumber
import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

from gridform import planner, report_pdf
from gridform.api import create_app

FIVE = "five_house_v1"
ASKED = [{"id": "Anna-EV", "request": {"kind": "ev", "bus_id": "house_4", "p_kw": 11}},
         {"id": "Berta-EV", "request": {"kind": "ev", "bus_id": "house_5", "p_kw": 11}}]


@pytest.fixture(scope="module")
def plan():
    return planner.solve(FIVE, ASKED)


def text(data):
    with pdfplumber.open(io.BytesIO(data)) as doc:
        return " ".join(" ".join(page.extract_text() for page in doc.pages).split())


def money(x, lang):
    s = f"{x:,.0f}"
    return s.replace(",", ".") if lang == "de" else s


@pytest.mark.parametrize("lang", ["en", "de"])
def test_every_request_the_total_and_the_saving_appear(plan, lang):
    data = report_pdf.build_area(plan, lang=lang, reference="AZ-17")
    assert data.startswith(b"%PDF") and 1 <= len(PdfReader(io.BytesIO(data)).pages) <= 2
    content = text(data)
    for r in plan["requests"]:
        assert r["id"] in content
    assert money(plan["total_eur"], lang) in content and money(plan["saving_eur"], lang) in content
    assert money(plan["one_by_one"]["total_eur"], lang) in content
    assert report_pdf.AREA_TEXT[lang]["title"] in content and "AZ-17" in content
    assert "not an official price" in content if lang == "en" else "kein offizieller Preis" in content


@pytest.mark.parametrize("lang", ["en", "de"])
def test_status_column_and_history(plan, lang):
    T = report_pdf.AREA_TEXT[lang]["states"]
    history = [{"at": f"2026-11-{n:02d}", "id": "Anna-EV", "text": f"entry-{n}"} for n in range(1, 13)]
    content = text(report_pdf.build_area(plan, decisions={"Anna-EV": {"status": "accepted"}, "Berta-EV": {"status": "changed"}},
                                         history=history, lang=lang))
    assert T["accepted"] in content and T["changed"] in content
    assert "entry-12" in content and "entry-3" in content and "entry-2 " not in content and "entry-1 " not in content
    assert T["open"] in text(report_pdf.build_area(plan, lang=lang))


@pytest.mark.parametrize("lang", ["en", "de"])
def test_unresolved_requests_are_listed(plan, lang):
    broken = copy.deepcopy(plan)
    # The report reads the unresolved requests from the decisions, not from the solver's list.
    broken["requests"][1]["decision"].update(key="unresolved", delivered_kw=0)
    head = report_pdf.AREA_TEXT[lang]["open_head"].format(ids="Berta-EV")
    assert head in text(report_pdf.build_area(broken, lang=lang))
    assert head not in text(report_pdf.build_area(plan, lang=lang))
    stale = copy.deepcopy(plan)
    stale["holds"], stale["unresolved"] = False, ["Berta-EV"]
    assert head not in text(report_pdf.build_area(stale, lang=lang))
    checked = copy.deepcopy(plan)
    checked["requests"][0]["status"] = "fails"
    assert report_pdf.AREA_TEXT[lang]["open_head"].format(ids="Anna-EV") in text(report_pdf.build_area(checked, lang=lang))


@pytest.mark.parametrize("lang", ["en", "de"])
def test_saving_only_when_like_for_like(plan, lang):
    T = report_pdf.AREA_TEXT[lang]
    apart = copy.deepcopy(plan)
    apart["comparison"].update(like_for_like=False, one_by_one_unresolved=["Berta-EV"])
    content = text(report_pdf.build_area(apart, lang=lang))
    assert T["summary_apart"].split("{why}")[0].format(n=2, alone=0, total=money(plan["total_eur"], lang) + " €",
                                                        one=money(plan["one_by_one"]["total_eur"], lang) + " €") in content
    assert T["obo_leaves"].format(ids="Berta-EV") in content
    saving = T["summary"].split("{saving}")[0].rsplit(";", 1)[1]
    assert saving not in content.replace(T["summary_apart"].split("{why}")[0].rsplit(";", 1)[1], "")


@pytest.mark.parametrize("lang", ["en", "de"])
def test_rejected_and_edited_plans(plan, lang):
    T = report_pdf.AREA_TEXT[lang]
    edited = copy.deepcopy(plan)
    edited["requests"][1]["decision"].update(key="reject", title="Connect at the requested 11 kW", delivered_kw=0)
    content = text(report_pdf.build_area(edited, lang=lang, edited=True))
    assert T["rejected"] in content and T["edited"] in content and plan["note"] not in content
    # A rejected request is the planner's choice, not one that cannot be connected; and no saving is claimed for it.
    assert T["rejected_head"].format(ids="Berta-EV") in content and T["open_head"].format(ids="Berta-EV") not in content
    assert T["plan_rejects"].format(ids="Berta-EV") in content and money(plan["saving_eur"], lang) + " €." not in content
    solved = text(report_pdf.build_area(plan, lang=lang))
    assert T["edited"] not in solved and T["rejected"] not in solved


def test_endpoint_passes_edited(client, plan):
    r = client.post("/api/plan/report/pdf", json={"network_id": FIVE, "plan": plan, "edited": True})
    assert r.status_code == 200 and report_pdf.AREA_TEXT["en"]["edited"] in text(r.content)


def test_capped_search_says_best_plan_and_never_cheapest(plan):
    capped = copy.deepcopy(plan)
    capped["search"]["capped"] = True
    capped["note"] = "A cheaper plan may exist. " + planner.NOTE   # the engine's capped note, without the phrase under test
    en, de = (text(report_pdf.build_area(capped, lang=l)) for l in ("en", "de"))
    assert "Best plan found within the search limit" in en and "cheapest" not in en.lower()
    assert "Suchgrenze" in de and "günstigste" not in de.lower()
    normal = text(report_pdf.build_area(plan))
    assert "within the search limit" not in normal.replace(plan["note"], "")


@pytest.mark.parametrize("bad", [{}, {"requests": []}])
def test_incomplete_plan_is_a_value_error(bad):
    with pytest.raises(ValueError):
        report_pdf.build_area(bad)


@pytest.fixture(scope="module")
def client():
    with TestClient(create_app(":memory:")) as c:
        yield c


def test_endpoint_returns_pdf(client, plan):
    r = client.post("/api/plan/report/pdf", json={"network_id": FIVE, "plan": plan, "lang": "de", "reference": "AZ"})
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert "attachment" in r.headers["content-disposition"] and r.content.startswith(b"%PDF")


@pytest.mark.parametrize("body", [{"network_id": FIVE, "plan": {}}, {"network_id": FIVE, "plan": {"requests": [1]}},
                                  {"network_id": FIVE}, {"network_id": FIVE, "plan": {}, "lang": "fr"}])
def test_endpoint_rejects_bad_plan_with_422(client, body):
    assert client.post("/api/plan/report/pdf", json=body).status_code == 422


def test_endpoint_rejects_oversized_body(client, plan):
    r = client.post("/api/plan/report/pdf", json={"network_id": FIVE, "plan": plan, "reference": "x" * 2_000_000})
    assert r.status_code == 413


def _set(plan, path, value):
    target = plan
    *head, last = path.split(".")
    for key in head:
        target = target[int(key)] if isinstance(target, list) else target[key]
    target[last] = value


WRONG_TYPE = [(path, value) for path in ("policy", "network_id", "note", "assumptions", "comparison",
                                         "comparison.like_for_like", "comparison.one_by_one_unresolved",
                                         "requests.0.status_alone", "requests.0.status", "requests.0.request.kind",
                                         "requests.0.decision.who_pays", "requests.0.decision.key", "requests.0.decision.title")
              for value in ([], {})
              if not (value == [] and path in ("assumptions", "comparison.one_by_one_unresolved"))]   # [] is a valid list


@pytest.mark.parametrize("path,value", WRONG_TYPE, ids=[f"{p}={v!r}" for p, v in WRONG_TYPE])
def test_endpoint_rejects_a_field_of_the_wrong_type_with_422(client, plan, path, value):
    bad = copy.deepcopy(plan)
    _set(bad, path, value)
    r = client.post("/api/plan/report/pdf", json={"network_id": FIVE, "plan": bad})
    assert r.status_code == 422, (path, r.status_code)


@pytest.mark.parametrize("lang", ["en", "de"])
def test_the_saving_is_the_checked_plans_own(plan, lang):
    """An edited plan carries the comparison of planner.check: the PDF prints its saving, or its reason, never its own."""
    T = report_pdf.AREA_TEXT[lang]
    checked = copy.deepcopy(plan)
    checked["requests"][1]["decision"].update(key="reject", delivered_kw=0)
    checked["total_eur"], checked["saving_eur"] = 38400, None
    checked["comparison"] = {"like_for_like": False, "reason": "different_requests", "one_by_one_unresolved": [],
                             "joint_unresolved": ["Berta-EV"], "plan_rejects": ["Berta-EV"], "plan_leaves": [], "one_by_one_leaves": []}
    content = text(report_pdf.build_area(checked, lang=lang, edited=True))
    assert T["summary_apart"].split(":")[0].split(". ")[-1] in content and T["plan_rejects"].format(ids="Berta-EV") in content
    claim = T["summary"].split("{saving}")[0].rsplit(";", 1)[1]
    assert claim not in content and claim + money(plan["one_by_one"]["total_eur"] - 38400, lang) not in content
    # A saving that is not one by one minus the total is refused.
    wrong = copy.deepcopy(plan)
    wrong["saving_eur"] = plan["saving_eur"] + 1000
    with pytest.raises(ValueError, match="saving_eur"):
        report_pdf.build_area(wrong, lang=lang)


@pytest.mark.parametrize("lang", ["en", "de"])
def test_a_plan_that_delivers_less_power_prints_the_reason_and_no_saving(plan, lang):
    T = report_pdf.AREA_TEXT[lang]
    checked = copy.deepcopy(plan)
    checked["requests"][1]["decision"].update(key="limit_power", delivered_kw=0.1)
    checked["saving_eur"] = None
    checked["comparison"] = {"like_for_like": False, "reason": "different_power", "one_by_one_unresolved": [],
                             "joint_unresolved": [], "plan_rejects": [], "plan_leaves": [], "one_by_one_leaves": [],
                             "plan_less_power": ["Berta-EV"], "plan_more_power": []}
    content = text(report_pdf.build_area(checked, lang=lang, edited=True))
    assert T["plan_less_power"].format(ids="Berta-EV") in content
    claim = T["summary"].split("{saving}")[0].rsplit(";", 1)[1]
    assert claim not in content


@pytest.mark.parametrize("lang", ["en", "de"])
def test_the_five_states_of_the_shared_status_model(plan, lang):
    T = report_pdf.AREA_TEXT[lang]["states"]
    content = text(report_pdf.build_area(plan, decisions={"Anna-EV": {"status": "requests"}, "Berta-EV": {"status": "rejected"}}, lang=lang))
    assert T["requests"] in content and T["rejected"] in content
