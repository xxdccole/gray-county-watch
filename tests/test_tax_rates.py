"""Offline checks against the Gray County Clerk's 2025 levy sheet."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import tax_rates  # noqa: E402


def test_printed_tax_units_and_totals():
    rates = tax_rates.load_rates()
    assert {code: unit["total"] for code, unit in rates.items()} == {
        "001": 167346, "501": 167346, "502": 167346, "002": 163518,
        "003": 163706, "004": 159526, "005": 156449, "010": 112012,
        "011": 125273, "012": 122645, "013": 109384, "020": 125610,
        "021": 122982, "030": 122822, "031": 129568, "032": 140526,
        "040": 127488, "041": 130116, "042": 116855, "043": 116855,
        "044": 114227, "050": 110067, "051": 141032, "060": 111364,
        "061": 142329, "070": 142648, "071": 124944, "072": 131690,
    }
    for unit in rates.values():
        mills = unit["mills"]
        assert mills["Gray County"] == 60095
        assert mills["Kansas building funds"] == 1500
        assert sum(mills.values()) == unit["total"]
    assert rates["001"] == rates["501"] == rates["502"]
    assert rates["043"]["mills"]["Pawnee Watershed No. 81"] == 2628
    assert "Pawnee Watershed No. 81" not in rates["044"]["mills"]
    assert "052" not in rates


def test_separate_school_and_recreation_funds():
    unit = tax_rates.load_rates()["005"]
    assert "Montezuma City" in unit["label"] and "USD 371" in unit["label"]
    assert unit["mills"] == {
        "Gray County": 60095, "Kansas building funds": 1500, "Montezuma City": 15500,
        "Montezuma Township": 2407, "USD 371 general": 20000, "USD 371 supplemental": 20225,
        "USD 371 capital outlay": 8000, "USD 371 bond and interest": 21240,
        "Recreation District 371": 3982, "Hospital District": 3500,
    }


@pytest.mark.parametrize("location,value", [
    (("year",), 2026),
    (("state", "Institutions Building"), 500.0),
    (("county", "General"), 6434),
    (("combinedTotal",), 61594),
    (("schools", "371", 3), 21241),
    (("fundSplits", "cities", "Ingalls", "General"), 30673),
    (("fundSplits", "recreation", "477", "Employee benefit"), 400),
    (("units", 0, 0), "001,501,052"),
    (("units", 0, 0), "001,501,501"),
    (("units", 0, 4), "PP"),
    (("units", 0, 5), 167345),
])
def test_reject_bad_source(tmp_path, monkeypatch, location, value):
    data = json.loads(tax_rates.SOURCE.read_text(encoding="utf-8"))
    target = data
    for key in location[:-1]:
        target = target[key]
    target[location[-1]] = value
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(tax_rates, "SOURCE", path)
    with pytest.raises(ValueError):
        tax_rates.load_rates()
