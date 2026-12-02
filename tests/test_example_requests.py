"""Every sample list in examples/requests/ parses without row errors on the network it documents."""
from pathlib import Path

import pytest

from gridform.batch import parse_requests

ROOT = Path(__file__).resolve().parent.parent
DIR = ROOT / "examples" / "requests"
NETWORK = {"training_street_two_chargers.csv": "five_house_v1", "template.csv": "five_house_v1",
           "village_today_mixed.csv": "simbench_rural3_v1", "village_many_chargers.csv": "simbench_rural3_v1",
           "city_today_mixed.csv": "simbench_urban6_v1"}


def test_every_example_file_is_listed():
    assert {p.name for p in DIR.glob("*.csv")} == set(NETWORK)


@pytest.mark.parametrize("name,network_id", sorted(NETWORK.items()))
def test_example_parses_without_row_errors(name, network_id):
    rows, errors = parse_requests((DIR / name).read_bytes(), name, network_id)
    assert errors == [] and rows


def test_many_chargers_has_twenty_ev_requests():
    rows, _ = parse_requests((DIR / "village_many_chargers.csv").read_bytes(), "x.csv", "simbench_rural3_v1")
    assert len(rows) == 20 and {r["request"].kind for r in rows} == {"ev"}


@pytest.mark.parametrize("sample,example", [("sample_requests_village.csv", "village_today_mixed.csv"),
                                            ("sample_requests_urban.csv", "city_today_mixed.csv")])
def test_app_samples_match_examples(sample, example):
    assert (ROOT / "src/gridform/web" / sample).read_bytes() == (DIR / example).read_bytes()
