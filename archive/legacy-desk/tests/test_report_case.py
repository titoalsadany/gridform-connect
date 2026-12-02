"""One-page Netzanschlussstudie for a stored charging-site study: content, both languages, the route, legacy results."""
import io
import json
import re
import time

import pdfplumber
import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

from gridform import report_pdf
from gridform.api import create_app


def text(data):
    with pdfplumber.open(io.BytesIO(data)) as doc:
        return " ".join(" ".join(page.extract_text() for page in doc.pages).split())


@pytest.fixture(scope="module")
def study(tmp_path_factory):
    app = create_app(tmp_path_factory.mktemp("case") / "gridform.db")
    with TestClient(app) as client:
        job = client.post("/api/planning-cases", json={}).json()["id"]
        for _ in range(300):
            record = client.get(f"/api/planning-cases/{job}").json()
            if record["state"] not in {"queued", "running"}:
                break
            time.sleep(0.1)
        assert record["state"] == "completed", record
        yield app, client, record


def fetch(client, job, **query):
    return client.get(f"/api/planning-cases/{job}/report.pdf", params=query)


def test_german_report_content(study):
    _, client, record = study
    res = fetch(client, record["id"], reference="AZ-17")
    assert res.status_code == 200 and res.headers["content-type"] == "application/pdf"
    assert res.headers["content-disposition"].startswith('attachment; filename="gridform-netzanschlussstudie-')
    assert len(PdfReader(io.BytesIO(res.content)).pages) == 1
    t = text(res.content)
    assert "Netzanschlussstudie · Ladeinfrastruktur" in t and "AZ-17" in t and record["id"][:8] in t
    assert "Ergebnis" in t and "Parallelkabel + gesteuertes Laden" in t and "Parallelkabel" in t
    assert "Maßgebende Grenze" in t and "house_5" in t and "Niedrigste Spannung" in t
    assert "−0,0405" in t and "0,9095" in t                                   # today, full power: value and margin
    assert "Varianten" in t and "Volle Leistung" in t and "Gesteuertes Laden" in t
    assert "eingehalten" in t and "abhängig von Last" in t and "überschritten" in t and "nicht erfüllt" in t
    assert "Noch zu prüfen" in t and "Fahrzeuge heute: 2" in t and "Gleichzeitigkeit" in t
    assert "Reale Netzdaten des Netzbetreibers" in t and "Schutz und Selektivität" in t
    assert "Vorabprüfung, keine Netzanschlusszusage. Kosten sind Planungsannahmen." in t


def test_english_report_and_chosen_decision(study):
    _, client, record = study
    url = f"/api/planning-cases/{record['id']}/decision"
    assert client.post(url, json={"stage": "today", "option": "cable"}).status_code == 200
    t = text(fetch(client, record["id"], lang="en").content)
    assert "Grid connection study" in t and "Still to verify" in t and "Vehicles today: 2" in t
    assert "Parallel cable + managed charging" in t and "Binding limit" in t and "−0.0405" in t
    assert "chosen: Parallel cable" in t and t.count("chosen") == 2    # decision column + today's limit row
    assert "Preliminary check, not a grid connection commitment." in t
    assert "chosen" not in text(report_pdf.build_case({**record, "decisions": {"latest": {}}}, lang="en"))


def test_no_passing_option_is_stated(study):
    _, _, record = study
    result = json.loads(json.dumps(record["result"]))
    reason = "No option passes both the grid check and the energy target: Full power exceeds a grid limit in every sampled case."
    result["stages"][1]["recommendation"] = {"option": None, "reason": reason}
    t = text(report_pdf.build_case({**record, "result": result}))
    assert "Keine Variante besteht die Prüfung." in t and "Keine Variante erfüllt Netzprüfung und Energieziel zugleich." in t
    assert "No option passes both" not in t
    assert "No option passes both" in text(report_pdf.build_case({**record, "result": result}, lang="en"))
    # with no recommendation the stage shows the full-power limit, labelled as without measure
    assert "p.u. mit Parallelkabel + gesteuertes Laden" not in t and "−0,0894 p.u. ohne Maßnahme" in t


def test_binding_rows_name_the_recommended_option(study):
    _, _, record = study
    cases = {s["stage"]: s for s in record["result"]["stages"]}
    de = text(report_pdf.build_case({**record, "decisions": {"latest": {}}}))
    for key, label in (("today", "Heute (2 Fahrzeuge)"), ("future", "Zukünftig (4 Fahrzeuge)")):
        stage = cases[key]
        row = next(o for o in stage["options"] if o["option"] == stage["recommendation"]["option"])
        name = report_pdf.CASE_TEXT["de"]["options"][row["option"]]
        b = row["binding"]
        assert b["margin"] >= 0                                               # the recommended option does not fail
        num = lambda x: f"{x:.4f}".replace(".", ",")
        # one row: stage, value / limit, margin with its sign, then the option the row describes
        assert re.search(re.escape(label) + r" .*? " + re.escape(f"{num(b['value'])} p.u. / 0,95 p.u. +{num(b['margin'])} p.u. mit {name}"), de)
        full = next(o for o in stage["options"] if o["option"] == "full_power")["binding"]
        assert full["margin"] < 0
        assert f"{num(full['value'])} p.u. / 0,95 p.u. −{num(abs(full['margin']))} p.u. ohne Maßnahme" in de


def test_german_report_has_no_english_reason(study):
    _, _, record = study
    t = text(report_pdf.build_case(record))
    for stage in record["result"]["stages"]:
        assert stage["recommendation"]["reason"] not in t
    assert "lowest-cost option" not in t and "per car" not in t and "EUR" not in t
    assert "Investition: 12.000 €" in t and "Energieziel von 12 kWh je Fahrzeug" in t


def test_report_route_scoping_and_state(study):
    app, client, record = study
    with TestClient(app) as other:
        assert fetch(other, record["id"]).status_code == 404
    assert fetch(client, "nope").status_code == 404
    assert fetch(client, record["id"], lang="fr").status_code == 422
    with app.state.store._connect() as db:
        owner = db.execute("SELECT owner FROM case_jobs WHERE id=?", (record["id"],)).fetchone()[0]
        db.execute("INSERT INTO case_jobs VALUES ('queued1', ?, 'queued', '2026-01-01T00:00:00+00:00', ?, NULL, NULL)",
                   (owner, json.dumps(record["input"])))
    assert fetch(client, "queued1").status_code == 409


def test_legacy_result_renders(study):
    app, client, record = study
    legacy = {"input": {"network_id": "five_house_v1", "bus_id": "house_5", "hours": 8},
              "baseline": {"status": "within_limits_all_samples", "cases": []},
              "stages": [{"stage": "today", "vehicles": 2, "options": [
                  {"option": "managed", "grid": {"status": "mixed_across_samples", "cases": []}, "power_kw": 4,
                   "requested_kwh_per_car": 12, "delivered_kwh_per_car": 12, "service_met": True, "investment_eur": None}]}]}
    with app.state.store._connect() as db:
        owner = db.execute("SELECT owner FROM case_jobs WHERE id=?", (record["id"],)).fetchone()[0]
        db.execute("INSERT INTO case_jobs VALUES ('legacy2', ?, 'completed', '2026-01-01T00:00:00+00:00', ?, ?, NULL)",
                   (owner, json.dumps(legacy["input"]), json.dumps(legacy)))
    res = fetch(client, "legacy2")
    assert res.status_code == 200 and len(PdfReader(io.BytesIO(res.content)).pages) == 1
    t = text(res.content)
    assert "Gesteuertes Laden" in t and "—" in t and "Noch zu prüfen" in t
    assert "Ergebnis" in t
