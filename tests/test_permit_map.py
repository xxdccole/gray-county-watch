import json
import sys
from copy import deepcopy
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import permit_map  # noqa: E402


def test_committed_map_data_matches_sources():
    out, meta = permit_map.build()
    for name, text in out.items():
        assert (permit_map.DIR / name).read_text(encoding="utf-8") == text, name
    assert meta["counts"]["pins"] == meta["counts"]["permit"] + meta["counts"]["request"]


def test_every_pin_is_sourced_and_honest_about_location():
    geo = json.loads((permit_map.DIR / "permits.geojson").read_text(encoding="utf-8"))
    for f in geo["features"]:
        p = f["properties"]
        lon, lat = f["geometry"]["coordinates"]
        assert 36.99 <= lat <= 40.01 and -102.06 <= lon <= -94.58, f["id"]
        assert p["sources"] and p["location_precision"] in permit_map.PRECISION
        assert p["as_of"] and p["evidence"] in permit_map.EVIDENCE
        if p["type"] == "spp_interconnection":
            assert p["project_id"] is None, "queue rows are never linked to a project without a record"


def test_segments_cover_every_project_and_section_codes_exist():
    segs = json.loads((permit_map.DIR / "segments.json").read_text(encoding="utf-8"))["segments"]
    secs = json.loads((permit_map.DIR / "sections.json").read_text(encoding="utf-8"))["sections"]
    codes = {c["code"] for g in secs for c in g["codes"]}
    records = json.loads((ROOT / "data/project-records.json").read_text(encoding="utf-8"))
    assert {s["project_id"] for s in segs} == {p["id"] for p in records["projects"]}
    assert all(set(s["sections"]) <= codes for s in segs)
    assert "C13" in codes and len(secs) >= 15


def test_rejects_bad_curated_rows(monkeypatch):
    original = json.loads((permit_map.SRC / "curated.json").read_text(encoding="utf-8"))
    for change in ({"status": "probably"}, {"project": "ZZ"}, {"findings": ["T-Z99"]}, {"segment": "MOON"},
                   {"sources": [{"label": "x", "url": "http://insecure.example"}]}):
        bad = deepcopy(original)
        bad["permits"][0].update(change)
        real = Path.read_text

        def fake(self, *a, **k):
            return json.dumps(bad) if self.name == "curated.json" else real(self, *a, **k)
        monkeypatch.setattr(Path, "read_text", fake)
        with pytest.raises(ValueError):
            permit_map.build()
        monkeypatch.setattr(Path, "read_text", real)


def test_county_context_is_not_a_substation():
    sites, counties = permit_map.sites()
    where = permit_map.locate("Chanute NW Neosho Cnty By Tioga Sub", "Chanute", sites, counties)
    assert where is None or where[2] != "substation" or "Neosho" not in where[3]
    assert permit_map.locate("Clark County 345kV", "Clark", sites, counties)[2] == "substation"


def test_routes_name_their_segment_kind_and_accuracy():
    routes = json.loads((permit_map.DIR / "routes.geojson").read_text(encoding="utf-8"))
    kinds = routes["metadata"]["kinds"]
    for r in routes["features"]:
        p = r["properties"]
        assert p["kind"] in kinds and p["accuracy"] and p["source"] and p["segment_id"]
    assert any(r["properties"]["segment_id"] == "T.TIE" and r["properties"]["kind"] == "route" for r in routes["features"])
