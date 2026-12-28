import json
import math
import re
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


# Data contract invariants [R2 claude-sonnet-5-6 2026-12-27]

def load(name):
    return json.loads((permit_map.DIR / name).read_text(encoding="utf-8"))


def positions(geom):
    if geom["type"] == "GeometryCollection":
        for g in geom["geometries"]:
            yield from positions(g)
        return
    def walk(c):
        if isinstance(c[0], (int, float)):
            yield c
        else:
            for x in c:
                yield from walk(x)
    yield from walk(geom["coordinates"])


def rings(geom):
    """(ring, is_exterior) for every polygon ring."""
    if geom["type"] == "GeometryCollection":
        for g in geom["geometries"]:
            yield from rings(g)
    for poly in ([geom["coordinates"]] if geom["type"] == "Polygon" else
                 geom["coordinates"] if geom["type"] == "MultiPolygon" else []):
        for i, ring in enumerate(poly):
            yield ring, i == 0


def test_pin_ids_are_unique_url_safe_and_derived_from_source_keys():
    pins = load("permits.geojson")["features"]
    ids = [f["id"] for f in pins]
    assert len(ids) == len(set(ids))
    curated = {r["id"] for r in json.loads((permit_map.SRC / "curated.json").read_text(encoding="utf-8"))["permits"]}
    assert curated <= set(ids)
    for f in pins:
        p = f["properties"]
        assert f["id"] == p["id"] and re.fullmatch(r"[A-Za-z0-9._-]+", p["id"]), p["id"]
        if p["type"] == "spp_interconnection":
            assert p["id"] == "spp-" + re.sub(r"\s+", "-", p["docket"])


def test_pin_required_fields_dates_units_and_layer():
    geo = load("permits.geojson")
    meta = geo["metadata"]
    assert geo["type"] == "FeatureCollection"
    assert meta["counts"]["pins"] == len(geo["features"])
    for key in ("as_of", "spp_queue_as_of", "wind_as_of"):
        assert permit_map.iso_date(meta[key]) and meta[key], key
    for f in geo["features"]:
        p = f["properties"]
        for key in ("title", "authority", "type", "status", "evidence", "as_of", "location_basis", "segment_id"):
            assert p[key], (p["id"], key)
        assert p["type_label"] == permit_map.TYPES[p["type"]]
        assert p["status_label"] == permit_map.STATUS[p["status"]]
        assert p["location_label"] == permit_map.PRECISION[p["location_precision"]]
        assert p["layer"] == ("request" if p["status"] in permit_map.REQUEST_STATUSES else "permit")
        for key in ("status_date", "deadline", "as_of"):
            assert permit_map.iso_date(p[key]), (p["id"], key, p[key])
        assert p["capacity_mw"] is None or 0 < p["capacity_mw"] < 10000, p["id"]
        assert p["voltage_kv"] is None or 34 <= p["voltage_kv"] <= 765, p["id"]


def test_every_source_resolves_to_a_link_or_a_named_record():
    anchors = (ROOT / "projects/index.html").read_text(encoding="utf-8")
    curated = {r["id"] for r in json.loads((permit_map.SRC / "curated.json").read_text(encoding="utf-8"))["permits"]}
    for f in load("permits.geojson")["features"]:
        for s in f["properties"]["sources"]:
            assert s["label"], f["id"]
            if s["url"].startswith("../projects/#"):
                assert 'id="%s"' % s["url"].split("#", 1)[1] in anchors, (f["id"], s["url"])
            elif s["url"]:
                assert s["url"].startswith("https://"), (f["id"], s["url"])
            else:  # a record with no public link must say where it is held
                assert f["id"] in curated and "on file" in s["label"], f["id"]


def test_counties_are_kansas_county_names():
    shapes = json.loads((ROOT / "data/wind-map/sources/context-ku_wind.geojson").read_text(encoding="utf-8"))
    shapes = {f["properties"]["NAME"].replace(" County", ""): f["geometry"]["coordinates"][0] for f in shapes["features"]}
    _, counties = permit_map.sites()
    assert set(shapes) == set(counties) - {"_places"}
    for f in load("permits.geojson")["features"]:
        p = f["properties"]
        assert set(p["counties"]) <= set(shapes), (p["id"], p["counties"])


def test_points_outside_their_named_county_are_all_listed():
    """Every pin type is checked. A new mismatch is looked at, then corrected or added to county-exceptions.csv."""
    pins = load("permits.geojson")["features"]
    outside, no_county = permit_map.county_check(pins)
    assert no_county == [f["id"] for f in pins if not f["properties"]["counties"]]
    assert permit_map.unlisted_outside(outside) == []
    rows = permit_map.read_csv(permit_map.SRC / "county-exceptions.csv")
    assert len({r["id"] for r in rows}) == len(rows) and all(r["reason"] for r in rows)


@pytest.mark.parametrize("precision", sorted(permit_map.PRECISION))
def test_a_misplaced_pin_of_any_precision_is_reported(precision):
    pin = deepcopy(load("permits.geojson")["features"][0])
    pin["properties"]["id"] = "test-pin"
    pin["properties"].update(counties=["Butler"], location_precision=precision)
    pin["geometry"]["coordinates"] = [-96.84, 37.78]
    assert permit_map.county_check([pin]) == ([], [])
    pin["geometry"]["coordinates"] = [-100.4, 37.7]
    outside, _ = permit_map.county_check([pin])
    assert outside == [("test-pin", ["Butler"], "Gray", precision)]
    assert permit_map.unlisted_outside(outside) == outside
    pin["properties"]["counties"] = []
    assert permit_map.county_check([pin]) == ([], ["test-pin"])


def test_a_listed_exception_covers_only_the_stated_counties():
    row = permit_map.read_csv(permit_map.SRC / "county-exceptions.csv")[0]
    named = row["named"].split("/")
    assert permit_map.unlisted_outside([(row["id"], named, row["point_in"], "substation")]) == []
    assert permit_map.unlisted_outside([(row["id"], named, "Gray", "substation")])
    assert permit_map.unlisted_outside([(row["id"], named, row["point_in"], "county")])


def test_county_names_keep_only_what_the_source_states():
    known = {"Ford", "Clark", "Neosho", "Linn", "Harper", "Kingman"}
    assert permit_map.county_names(["Ford County"], known) == ["Ford"]
    assert permit_map.county_names(["Harper and Kingman"], known) == ["Harper", "Kingman"]
    assert permit_map.county_names(["Neoshoe County"], known) == ["Neosho"]
    assert permit_map.county_names(["Linn KS and Bates MO"], known) == ["Linn"]
    assert permit_map.county_names(["Dodge City", ""], known) == []
    # A town and direction before a name marked as a county.
    known = {"Butler", "Ellsworth", "Cherokee", "Hays"}
    assert permit_map.county_names(["Beaumont SE Butler Cnty"], known) == ["Butler"]
    assert permit_map.county_names(["Salina NC Ellsworth Cnty", "Riverton SE Cherokee County"], known) == ["Ellsworth", "Cherokee"]
    assert permit_map.county_names(["South Hays", "Brownell County"], known) == []


def test_pins_keep_a_county_their_source_marks_as_one():
    known = set(permit_map.sites()[1]) - {"_places"}
    marked = 0
    for f in load("permits.geojson")["features"]:
        p = f["properties"]
        for name in re.findall(r"(\w+) (?:County|Cnty)\b", p["county_text"] or ""):
            name = permit_map.COUNTY_ALIAS.get(name, name)
            if name in known:
                marked += 1
                assert name in p["counties"], (p["id"], p["county_text"])
    assert marked


def test_readme_describes_the_county_fields_and_the_exception_list():
    readme = (permit_map.DIR / "README.md").read_text(encoding="utf-8")
    for term in ("`counties`", "`county_text`", "Nearest Town or County", "`sources/county-exceptions.csv`"):
        assert term in readme, term


def test_ring_direction_is_checked_against_known_rings():
    east_north_west = [[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]  # counterclockwise by construction
    clockwise = east_north_west[::-1]
    assert permit_map.signed_area(east_north_west) == 1 and permit_map.signed_area(clockwise) == -1
    wrong = {"type": "Polygon", "coordinates": [clockwise, east_north_west]}
    assert permit_map.right_hand(wrong)["coordinates"] == [east_north_west, clockwise]


def test_geojson_follows_rfc_7946():
    pins, routes = load("permits.geojson")["features"], load("routes.geojson")["features"]
    south, north, west, east = permit_map.BBOX
    for f in pins + routes:
        assert f["type"] == "Feature"
        for lon, lat, *_ in positions(f["geometry"]):
            assert west <= lon <= east and south <= lat <= north, f["properties"]
        for ring, exterior in rings(f["geometry"]):
            assert len(ring) >= 4 and ring[0] == ring[-1]
            assert (permit_map.signed_area(ring) > 0) == exterior, f["properties"]["segment_id"]


def test_segments_and_routes_have_no_orphans_or_dangling_ids():
    pins = {f["id"]: f["properties"] for f in load("permits.geojson")["features"]}
    routes = load("routes.geojson")["features"]
    doc = load("segments.json")
    ids = [s["id"] for s in doc["segments"]]
    assert len(ids) == len(set(ids))
    records = json.loads((ROOT / "data/project-records.json").read_text(encoding="utf-8"))
    projects = {p["id"] for p in records["projects"]}
    assert set(ids) == {"%s.%s" % (p, k) for p in projects for k in permit_map.SEGMENTS}
    listed = [pid for s in doc["segments"] for pid in s["pins"]]
    assert sorted(listed) == sorted(i for i, p in pins.items() if p["project_id"])
    for s in doc["segments"]:
        assert s["id"] == "%s.%s" % (s["project_id"], s["segment"])
        assert all(pins[i]["segment_id"].split(".")[:2] == [s["project_id"], s["segment"]] for i in s["pins"])
        assert s["routes"] == sum(r["properties"]["segment_id"].split(".")[:2] == [s["project_id"], s["segment"]]
                                  for r in routes)
    for r in routes:
        q = r["properties"]
        parts = q["segment_id"].split(".")
        if parts[0] in projects:
            assert ".".join(parts[:2]) in ids, q["segment_id"]
        else:
            assert q["segment_id"] in permit_map.SEGMENTS
        if "pin" in q:
            assert q["pin"] in pins and pins[q["pin"]]["segment_id"] == q["segment_id"], q["pin"]
    for i, p in pins.items():
        assert p["project_id"] is None or p["project_id"] in projects, i
        parts = p["segment_id"].split(".")
        assert parts[:2 if p["project_id"] else 1] == ([p["project_id"]] if p["project_id"] else []) + [p["segment"]], i


def test_thresher_gen_tie_legs_form_one_connected_line():
    legs = [r["geometry"]["coordinates"] for r in load("routes.geojson")["features"]
            if r["properties"]["segment_id"] == "T.TIE" and r["properties"]["kind"] == "route"]

    def metres(p, a, b):
        k = math.cos(math.radians(p[1]))
        px, py, ax, ay, bx, by = p[0] * k, p[1], a[0] * k, a[1], b[0] * k, b[1]
        dx, dy = bx - ax, by - ay
        t = max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy or 1)))
        return math.hypot(px - ax - t * dx, py - ay - t * dy) * 111320

    def touches(a, b):
        return any(metres(e, p, q) < 100 for x, y in ((a, b), (b, a)) for e in (x[0], x[-1]) for p, q in zip(y, y[1:]))

    reached = {0}
    while True:
        more = {j for j in range(len(legs)) if j not in reached and any(touches(legs[i], legs[j]) for i in reached)}
        if not more:
            break
        reached |= more
    assert legs and len(reached) == len(legs)


SECTION_TITLES = [
    "Core review", "Discretionary zoning · Golden factors", "Plats and public improvements", "Housing and neighborhoods",
    "Commerce, institutions and events", "Reuse, demolition and contamination", "Transportation and freight",
    "Excavation and buried networks", "Water and wastewater", "Drainage, floodplains and waterways",
    "Habitat, heritage and consultation", "Farms, ranches and livestock", "Airspace and visibility",
    "Electric lines and substations", "Generation, storage and large loads",
    "Industry, air emissions and process hazards", "Mining, oil, gas and pipelines", "Solid and hazardous waste",
    "Telecom and wireless", "Public finance and incentives"]


def test_section_ids_keep_their_meaning():
    """S-ids are positional: add new worksheet groups at the end so published ids never move."""
    groups = load("sections.json")["sections"]
    assert [g["id"] for g in groups] == ["S%02d" % n for n in range(1, len(groups) + 1)]
    assert [g["title"] for g in groups][:len(SECTION_TITLES)] == SECTION_TITLES
    codes = [c["code"] for g in groups for c in g["codes"]]
    assert len(codes) == len(set(codes))
    assert {c for _, cs in permit_map.SEGMENTS.values() for c in cs} <= set(codes)


def test_map_data_links_only_listed_public_sources():
    files = [f for f in permit_map.DIR.rglob("*") if f.is_file()]
    assert any(f.name == "curated.json" for f in files)
    for f in files:
        assert not permit_map.unlisted_hosts(f.read_text(encoding="utf-8")), f.name
    assert permit_map.unlisted_hosts("see https://unlisted.example/x") == ["unlisted.example"]


def test_builder_rejects_broken_contract_rows(monkeypatch):
    original = json.loads((permit_map.SRC / "curated.json").read_text(encoding="utf-8"))
    real = Path.read_text
    for change in ({"id": "T county"}, {"status_date": "12/15/2026"}, {"counties": ["Grey"]},
                   {"candidate_projects": [{"project": "ZZ", "basis": "x"}]},
                   {"sources": [{"label": "x", "url": "../projects/#T-Z99"}]}, {"sources": [{"url": ""}]},
                   {"notes": "see https://unlisted.example/record"}):
        bad = deepcopy(original)
        bad["permits"][0].update(change)

        def fake(self, *a, **k):
            return json.dumps(bad) if self.name == "curated.json" else real(self, *a, **k)
        monkeypatch.setattr(Path, "read_text", fake)
        with pytest.raises(ValueError):
            permit_map.build()
        monkeypatch.setattr(Path, "read_text", real)
