"""Data checks for the Kansas wind map. [R3 claude-opus-5-5 2026-12-22]"""
import csv
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "data/wind-map/ks-wind.js"


def load():
    return json.loads(JS.read_text(encoding="utf-8")[len("window.KS_WIND="):-2])


def test_rebuild_matches_committed():
    before = JS.read_bytes()
    subprocess.run([sys.executable, "-B", str(ROOT / "scripts/wind_map.py")], check=True, capture_output=True)
    assert JS.read_bytes() == before


def test_every_point_accounted_for():
    d = load()
    us = list(csv.DictReader((ROOT / "data/wind-map/sources/uswtdb-ks-turbines.csv").open(encoding="utf-8")))
    faa = list(csv.DictReader((ROOT / "data/wind-map/sources/faa-ks-wind.csv").open(encoding="utf-8")))
    assert sum(1 for q in d["pts"] if q[4] == "op") == len(us)
    assert len(d["pts"]) - len(us) + sum(d["skipped"].values()) == len(faa)
    asns = [q[5] for q in d["pts"] if q[5] and q[4] != "op"]  # USGS itself repeats 2 ASNs
    assert len(asns) == len(set(asns))
    assert all(-102.1 < q[0] < -94.5 and 36.9 < q[1] < 40.1 for q in d["pts"])
    assert sum(p["n"] for p in d["projects"]) == len(d["pts"])


def test_projects_and_privacy():
    d = load()
    names = {p["name"] for p in d["projects"]}
    assert "Thresher Wind" in names and "Triton Wind" in names
    for q in d["pts"]:
        if q[8] in ("small", "cluster"):
            assert q[7] == ""


def test_solar_layer():
    s = json.loads((ROOT / "data/wind-map/ks-solar.js").read_text(encoding="utf-8")[len("window.KS_SOLAR="):-2])
    before = (ROOT / "data/wind-map/ks-solar.js").read_bytes()
    subprocess.run([sys.executable, "-B", str(ROOT / "scripts/solar_map.py")], check=True, capture_output=True)
    assert (ROOT / "data/wind-map/ks-solar.js").read_bytes() == before
    ids = {p["id"] for p in s["projects"]}
    assert {f["properties"]["project_id"] for f in s["features"]} == ids
    assert sum(p["n"] for p in s["projects"]) == len(s["features"])
    names = {p["name"] for p in s["projects"]}
    assert {"Thresher Solar", "Boot Hill Energy Storage", "Pixley Solar Energy"} <= names
    assert not any(f["properties"]["project_id"].startswith("spp-") for f in s["features"])


def test_asset_layer():
    before = (ROOT / "data/wind-map/ks-assets.js").read_bytes()
    subprocess.run([sys.executable, "-B", str(ROOT / "scripts/asset_map.py")], check=True, capture_output=True)
    assert (ROOT / "data/wind-map/ks-assets.js").read_bytes() == before
    a = json.loads(before.decode("utf-8")[len("window.KS_ASSETS="):-2])
    subs = {(f["properties"]["project"], f["properties"]["sub"]) for f in a["features"]}
    assert ("Grain Belt Express", "Meade-Dodge City 345 kV AC collector: KCC-approved route (current)") in subs
    grid = [f for f in a["features"] if f["properties"]["cat"] == "grid"]
    assert grid and all(f["properties"]["precision"] for f in grid)
    assert all(f["properties"]["cat"] in a["cats"] for f in a["features"])
    hv = [f for f in a["features"] if f["properties"]["sub"].startswith("Phase 1 HVDC main line")]
    assert len(hv) == 1 and "energy.gov" in hv[0]["properties"]["basis"] and "1 km" in hv[0]["properties"]["precision"]
    xs = [c[0] for part in hv[0]["geometry"]["coordinates"] for c in part]
    assert -100.0 < min(xs) and max(xs) < -91.9  # Ford County, Kansas to Callaway County, Missouri


def test_context_layer():
    before = (ROOT / "data/wind-map/ks-context.js").read_bytes()
    subprocess.run([sys.executable, "-B", str(ROOT / "scripts/context_map.py")], check=True, capture_output=True)
    assert (ROOT / "data/wind-map/ks-context.js").read_bytes() == before
    c = json.loads(before.decode("utf-8")[len("window.KS_CONTEXT="):-2])
    layers = {f["properties"]["layer"] for f in c["features"]}
    assert {"tx345", "apt", "mtr", "sua", "lepc", "whcr", "subs"} <= layers <= set(c["layers"])
    # private-use airfields carry only the FAA identifier, never an owner or field name
    priv = [f["properties"] for f in c["features"] if f["properties"]["layer"] == "apt_priv"]
    assert priv and all(p["label"].startswith("Private-use ") and not p["detail"] for p in priv)
    assert all(f["properties"]["source"] for f in c["features"])
    counties = [f["properties"] for f in c["features"] if f["properties"]["layer"].startswith("rules_")]
    assert len(counties) == 105 and len({p["label"] for p in counties}) == 105
    gray = next(p for p in counties if p["label"] == "Gray County")
    assert gray["detail"].startswith("Gray County Watch:") and gray["links"][0]["u"].startswith("https://www.grayco.org/")
    assert all(l["u"].startswith("http") and " " not in l["u"] for p in counties for l in p.get("links", []))


def test_units_and_decided_reminders():
    d = load()
    by = {q[5]: q for q in d["pts"] if q[5]}
    assert by["2012-WTE-625-OE"][6] == 427  # USGS 130.1 m tip height, shown in feet
    assert by["2010-WTE-12251-OE"][4] == "ex"  # Reminder with a 2010 No Hazard determination, expired 2012
