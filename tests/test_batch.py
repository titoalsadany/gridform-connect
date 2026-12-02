"""Batch request checks reuse the single-request engine and never trust the file."""
import io
import pytest
from fastapi.testclient import TestClient
from gridform import engine
from gridform.api import create_app
from gridform.batch import BatchError, parse_requests, run_batch
from gridform.models import StudyInput


def test_german_csv_with_semicolons_and_decimal_comma():
    rows, errors = parse_requests("id;kind;bus;p_kw\nA;Wallbox;Haus 5;7,4\n".encode(), "x.csv")
    assert errors == []
    assert rows[0]["request"].model_dump() == {"kind": "ev", "bus_id": "house_5", "p_kw": 7.4, "q_kvar": 0}


def test_bad_rows_are_reported_and_skipped_not_fatal():
    text = "id,kind,bus,p_kw\nok,ev,5,11\nbad1,heater,5,11\nbad2,ev,9,11\nbad3,ev,5,abc\nbad4,ev,5,9999\nok,pv,1,3\n"
    rows, errors = parse_requests(text.encode(), "x.csv")
    assert [r["id"] for r in rows] == ["ok"]
    assert [e["row"] for e in errors] == [3, 4, 5, 6, 7]
    assert "duplicate" in errors[-1]["message"]


def test_ids_are_sanitised():
    rows, _ = parse_requests('id,kind,bus,p_kw\n"<img src=x>:1",ev,5,11\n'.encode(), "x.csv")
    assert rows[0]["id"] == "imgsrcx1"


@pytest.mark.parametrize("data,name", [(b"", "x.csv"), (b"a,b\n1,2\n", "x.csv"), (b"id,kind,bus,p_kw\n", "x.txt"),
                                       (b"not a zip", "x.xlsx"), (b"x" * 1_000_001, "x.csv")], ids=["empty", "bad-columns", "bad-extension", "bad-xlsx", "oversized"])
def test_unusable_files_are_rejected(data, name):
    with pytest.raises(BatchError):
        parse_requests(data, name)


def test_xlsx_upload_is_read():
    from openpyxl import Workbook
    book = Workbook(); book.active.append(["id", "kind", "bus", "p_kw"]); book.active.append(["X1", "pv", 2, 8])
    buffer = io.BytesIO(); book.save(buffer)
    rows, errors = parse_requests(buffer.getvalue(), "list.xlsx")
    assert errors == [] and rows[0]["request"].kind == "pv" and rows[0]["request"].p_kw == 8


def test_batch_matches_single_engine_result():
    rows, errors = parse_requests(b"id,kind,bus,p_kw\nA,ev,5,11\nB,ev,5,4.2\n", "x.csv")
    out = run_batch(rows, errors)
    single = engine.assess(StudyInput(request={"kind": "ev", "bus_id": "house_5", "p_kw": 11}))
    case = next(c for c in single["cases"] if c["scenario"] == "high_demand" and c["load_multiplier"] == 1.0)
    assert out["variants"]["A"]["cases"]["last_1.0"]["V"][-1] == round(case["proposed"]["buses"][-1]["vm_pu"], 4)
    assert out["base"]["last_1.0"]["V"][-1] == round(case["baseline"]["buses"][-1]["vm_pu"], 4)
    assert out["variants"]["A"]["hash"] == single["provenance"]["study_hash"][:8]
    assert out["variants"]["A"]["rob"] == "violation_all_samples"
    assert out["summary"] == {"total": 2, "within": 0, "mixed": 1, "violation": 1, "indeterminate": 0}


def test_a_variant_keeps_the_reactive_power_of_its_row():
    # a grid project saves each added request from its variant, q_kvar included
    rows, errors = parse_requests(b"id,kind,bus,p_kw,q_kvar\nA,pv,5,6,-2.5\nB,ev,5,4.2\n", "x.csv")
    out = run_batch(rows, errors)
    assert (out["variants"]["A"]["q"], out["variants"]["B"]["q"]) == (-2.5, 0)


def demo_list(client, file, network, mode="independent"):
    """A shipped demo request list (as a project's "Load the demo requests" sends it) checked by /api/batch."""
    return client.post(f"/api/batch?filename={file}&network={network}&mode={mode}", content=client.get(f"/{file}").content)


def test_api_upload_sample_and_errors(tmp_path):
    client = TestClient(create_app(tmp_path / "s.sqlite3"))
    sample = demo_list(client, "sample_requests.csv", "five_house_v1")
    assert sample.status_code == 200 and sample.json()["summary"]["total"] == 8
    up = client.post("/api/batch?filename=r.csv", content=b"id,kind,bus,p_kw\nA,ev,5,11\nZ,ev,7,1\n")
    assert up.status_code == 200
    assert up.json()["order"] == ["A"] and up.json()["errors"][0]["row"] == 3
    assert client.post("/api/batch?filename=r.csv", content=b"nope").status_code == 422
    assert client.post("/api/batch?filename=r.csv", content=b"id,kind,bus,p_kw\nZ,ev,7,1\n").json()["error"]["code"] == "no_valid_requests"
    assert client.get("/sample_requests.csv").status_code == 200


def test_village_sample_is_a_realistic_mix(tmp_path):
    client = TestClient(create_app(tmp_path / "v.sqlite3"))
    s = demo_list(client, "sample_requests_village.csv", "simbench_rural3_v1").json()["summary"]
    assert s["total"] == 14 and s["indeterminate"] == 0
    assert s["violation"] + s["mixed"] >= 3 and s["within"] >= 6   # the demo must show failures and passes


def test_an_id_longer_than_24_characters_is_a_row_error_not_cut():
    rows, errors = parse_requests(f"id,kind,bus,p_kw\n{'A' * 25},ev,5,11\n{'B' * 24},ev,4,11\n".encode(), "x.csv")
    assert [r["id"] for r in rows] == ["B" * 24]
    assert [(e["row"], e["message"]) for e in errors] == [(2, "id is longer than 24 characters")]
