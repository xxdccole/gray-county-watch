"""Check the public record trail, status coverage and reproducible case exclusions."""
from pathlib import Path
import csv
import json
from collections import Counter

ROOT = Path(__file__).resolve().parents[1]


def test_triton_november_snapshot():
    with (ROOT / "projects/Triton-FAA-2026-11.csv").open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == len({r["ASN"] for r in rows}) == 665
    assert all(r["Source"].endswith("excel_202611.zip") for r in rows)
    prior = {r["PASN"] for r in rows if r["PASN"]}
    keep = [r for r in rows if r["ASN"] not in prior]
    assert keep == [r for r in rows if r["Disposition"] == "retain"]
    assert len({(r["LAT_DD"], r["LON_DD"]) for r in keep}) == 643
    assert Counter(r["StrCnty"] for r in keep) == {"Finney": 121, "Gray": 298, "Haskell": 224}
    assert {r["STATUS"] for r in keep} == {"Pending"}
    assert {r["AglProposed"] for r in keep} == {"656"}


def test_finney_scope():
    data = json.loads((ROOT / "data/project-records.json").read_text(encoding="utf-8"))
    items = {r["id"]: r for r in data["issues"] if r["id"][0] in "LSBGW"}
    assert len(items) == 70
    assert all(r.get("review") in {"open", "partial", "later", "resolved"} for r in items.values())
    assert "0550199" in items["G-I01"]["found"]
    assert all(not r.get("firstFor") or not r.get("defer") for r in data["records"])
    assert all(r["items"] and not all(k in items and items[k]["review"] == "resolved"
                                      for k in r["items"]) for r in data["records"])


def test_runway_comparison_matches_candidates():
    with (ROOT / "projects/Triton-FAA-2026-11.csv").open(encoding="utf-8") as f:
        kept = {r["ASN"]: r["StrCnty"] for r in csv.DictReader(f) if r["Disposition"] == "retain"}
    with (ROOT / "projects/Triton-Runway-Screen.csv").open(encoding="utf-8") as f:
        screen = list(csv.DictReader(f))
    assert len(screen) == len(kept)
    assert {r["CandidateASN"]: r["County"] for r in screen} == kept
    assert min(float(r["DistanceMilesToCenterline"]) for r in screen if r["County"] == "Finney") == 6.693
