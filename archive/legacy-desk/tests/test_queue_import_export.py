"""Queue mode, network import with data check, and the Excel report."""
import io
import json

import pandapower as pp
import pandapower.networks as pn
import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from gridform.api import create_app
from gridform.batch import parse_requests, run_batch
from gridform.fixes import fixes_for
from gridform.imports import ImportRejected, import_network
from gridform.models import ConnectionRequest
from gridform.network import connection_buses, topology
from gridform.report import build_xlsx

VILLAGE = "simbench_rural3_v1"
HOLDS = "within_limits_all_samples"


def _rows(text, network=VILLAGE):
    rows, errors = parse_requests(text.encode(), "q.csv", network)
    assert errors == []
    return rows


def test_queue_adds_approved_requests_to_the_grid():
    # Home 12 can take 14 kW on its own: one 11 kW charger fits, two do not.
    rows = _rows("id,kind,bus,p_kw\nA,ev,12,11\nB,ev,12,11\n")
    alone = run_batch(rows, network_id=VILLAGE)
    queued = run_batch(rows, network_id=VILLAGE, mode="queue")
    assert [alone["variants"][k]["rob"] for k in "AB"] == [HOLDS, HOLDS]
    a, b = queued["variants"]["A"], queued["variants"]["B"]
    assert a["approved"] and a["existing"] == [] and a["position"] == 1
    assert b["existing"] == [{"id": "A", "kind": "ev", "bus_id": "home_12", "p_kw": 11.0, "q_kvar": 0.0}]
    assert b["rob"] != HOLDS and not b["approved"]
    # B's "before" already contains A: lower voltage at home 12 than on today's grid
    i = [x["id"] for x in topology(VILLAGE)["buses"]].index("home_12")
    assert b["base"]["last_0.9"]["V"][i] < queued["base"]["last_0.9"]["V"][i]
    assert queued["summary"]["approved"] == 1 and queued["mode"] == "queue"


def test_fixes_see_the_requests_approved_before():
    first = ConnectionRequest(kind="ev", bus_id="home_12", p_kw=11)
    alone = fixes_for(first, network_id=VILLAGE)
    after = fixes_for(first, network_id=VILLAGE, existing=(first,))
    assert alone["original"]["holds"] and alone["fixes"] == []
    assert not after["original"]["holds"] and after["fixes"]


_KERBER = pp.to_json(pn.create_kerber_dorfnetz()).encode()   # the factory picks some cable types at random


def _kerber_json():
    return _KERBER


def test_import_accepts_a_radial_network_and_it_can_be_checked():
    network_id, report = import_network(_kerber_json(), "dorf.json")
    assert network_id.startswith("upload_")
    assert len(connection_buses(network_id)) == 57
    assert any(r["check"] == "Bus coordinates" and r["level"] == "warn" for r in report)
    topo = topology(network_id)
    assert topo["totals"]["homes"] == 57 and topo["station"]["sn_kva"] == 400 and topo["data_report"] == report
    out = run_batch(_rows("id,kind,bus,p_kw\nX,ev,5,11\n", network_id), network_id=network_id)
    assert out["variants"]["X"]["bus"] == "home_5" and out["variants"]["X"]["cases"]
    assert import_network(_kerber_json(), "again.json")[0] == network_id    # same data, same id


def test_import_reads_pandapower_excel():
    buf = io.BytesIO(); pp.to_excel(pn.create_kerber_dorfnetz(), buf)
    network_id, _ = import_network(buf.getvalue(), "dorf.xlsx")
    assert len(connection_buses(network_id)) == 57


def test_import_rejects_rings_code_and_other_formats():
    ring = pn.create_kerber_dorfnetz(); pp.create_line(ring, 5, 9, 0.05, "NAYY 4x50 SE")
    with pytest.raises(ImportRejected, match="ring or mesh"):
        import_network(pp.to_json(ring).encode(), "ring.json")
    doc = json.loads(_kerber_json())
    doc["_object"]["evil"] = {"_module": "os", "_class": "system", "_object": "echo"}
    with pytest.raises(ImportRejected, match="other than network tables"):
        import_network(json.dumps(doc).encode(), "evil.json")
    with pytest.raises(ImportRejected, match="not a pandapower network"):
        import_network(b'{"x": 1}', "other.json")
    with pytest.raises(ImportRejected, match="neither"):
        import_network(b"a,b", "net.csv")


def test_import_handles_switches_and_reports_them():
    net = pn.create_kerber_dorfnetz()
    extra = pp.create_bus(net, 0.4); pp.create_load(net, extra, 0.002)
    pp.create_switch(net, 3, extra, "b", closed=True)          # coupling: merged into bus 3
    pp.create_switch(net, 4, 3, "l", closed=False)             # open switch on the cable to bus 5
    network_id, report = import_network(pp.to_json(net).encode(), "sw.json")
    checks = {r["check"]: r for r in report}
    assert "1 open line switch" in checks["Switches"]["found"] and "1 bus coupling" in checks["Switches"]["found"]
    assert checks["Unsupplied parts"]["found"].startswith("1 bus")
    assert len(connection_buses(network_id)) == 56                 # one home cut off by the open switch


def test_api_import_rejection_carries_the_report(tmp_path):
    client = TestClient(create_app(tmp_path / "s.sqlite3"))
    ring = pn.create_kerber_dorfnetz(); pp.create_line(ring, 5, 9, 0.05, "NAYY 4x50 SE")
    r = client.post("/api/networks/import?filename=ring.json", content=pp.to_json(ring).encode())
    assert r.status_code == 422 and r.json()["error"]["code"] == "import_rejected"
    assert any(row["level"] == "block" for row in r.json()["error"]["report"])
    ok = client.post("/api/networks/import?filename=dorf.json", content=_kerber_json()).json()
    assert client.get(f"/api/networks/{ok['id']}/topology").status_code == 200
    assert client.get("/api/networks/upload_000000000000/topology").status_code == 404


def test_excel_report_matches_the_results(tmp_path):
    rows = _rows("id,kind,bus,p_kw\nA,ev,24,22\nB,pv,63,40\n")
    result = run_batch(rows, network_id=VILLAGE, mode="queue")
    client = TestClient(create_app(tmp_path / "s.sqlite3"))
    r = client.post("/api/export/xlsx", content=json.dumps(result).encode())
    assert r.status_code == 200
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ["Summary", "Voltages (worst case)", "Cable loading (worst case)", "Assumptions"]
    head = [c.value for c in wb["Summary"][1]]
    a = dict(zip(head, [c.value for c in wb["Summary"][2]]))
    assert a["Request"] == "A" and a["Approved"] == "no" and a["Closest limit at"] == "home_24"
    assert a["Value"] == 0.8889 and a["Margin (pp)"] < 0                       # the known result for this request
    volts = wb["Voltages (worst case)"]
    assert volts.max_row == len(topology(VILLAGE)["buses"]) + 1
    assert client.post("/api/export/xlsx", content=b'{"meta":{}}').status_code == 422
    assert build_xlsx(result)[:2] == b"PK"
