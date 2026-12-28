"""Build the Kansas permit map data: one pin per permit, decision or interconnection request.

Usage: python -B scripts/permit_map.py [--check]
Inputs (data/permit-map/sources/): curated.json, spp-gi-active-ks.csv, sites.csv, eia860m-ks.csv,
ks-county-centroids.csv, county-exceptions.csv, ford-county-cup.geojson (scripts/fetch_ford_gis.py),
thresher-cup-map-v5.geojson; data/project-records.json; projects/worksheet.js (analysis sections).
Outputs (data/permit-map/): permits.geojson (pins), routes.geojson (lines and areas by segment),
segments.json, sections.json.
Rules only, no network. A pin never claims more precision than its source: a substation
point marks the substation, a county point marks the county.
[R3 claude-opus-5-5 2026-12-20]
Integrity checks, county names, ring winding and URL-safe queue ids and a public link host list added [R2 claude-sonnet-5-6 2026-12-27].
"""
import csv
import json
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "data/permit-map"
SRC = DIR / "sources"
BBOX = (36.99, 40.01, -102.06, -94.58)  # Kansas lat/lon bounds

STATUS = {
    "filed": "Application filed", "under_review": "Under review", "approved": "Approved",
    "approved_conditions": "Approved with conditions", "approved_in_part": "Approved in part",
    "conditional": "Conditional action, condition not yet confirmed", "denied": "Denied",
    "executed": "Agreement executed", "construction": "Under construction", "in_service": "In service", "study": "In study",
    "pending": "Agreement pending", "suspended": "Suspended", "withdrawn": "Withdrawn",
    "unknown": "Not yet identified",
}
TYPES = {
    "county_land_use": "County land-use permit", "county_agreement": "County agreement",
    "road_vacation": "Road vacation", "kcc_siting": "KCC transmission siting permit",
    "spp_interconnection": "SPP generator interconnection", "spp_service_agreement": "SPP service agreement",
    "faa_determination": "FAA obstruction studies (wind turbines)",
    "eia_planned": "Planned generator reported to EIA",
}
EIA_STATUS = {"(P)": "under_review", "(L)": "under_review", "(T)": "approved", "(U)": "construction",
              "(V)": "construction", "(TS)": "construction", "(OT)": "unknown"}
# A plant reported to EIA under a GCW project's name is a lead for that project, not a link.
EIA_CANDIDATES = {"Boot Hill Energy Storage": ("O", "Same plant name in EIA-860M")}
# A built wind project whose name matches a GCW project is a lead, not a link.
WIND_CANDIDATES = {"Iron Star": ("I", "Same project name in the U.S. Wind Turbine Database"),
                   "Ironwood I": ("N", "Same name; the GCW finding concerns a laydown yard, and the database shows 2025 FAA studies for this project")}
# Layer "permit" = a decision or signed agreement; "request" = still in study or awaiting signature.
REQUEST_STATUSES = {"study", "pending", "filed", "under_review", "unknown", "withdrawn"}
EVIDENCE = {"documented", "calculation", "inference", "proposed", "unresolved"}
PRECISION = {
    "site": "Mapped facility (OpenStreetMap or the turbine database)",
    "substation": "Point of interconnection substation (OpenStreetMap)",
    "line_endpoint": "One end of the line named as the point of interconnection",
    "permit_area": "Centre of the permit area (county GIS or the notice's legal description)",
    "county": "County internal point; exact site not mapped",
    "town": "Town the source names as nearest; exact site not mapped",
}
FORD_STATUS = {"Approve": "approved", "Deny": "denied", "Tabled": "under_review", "Returned": "under_review"}
# Thresher KMZ layers -> segment, kind. Gen-tie legs and substations get their own segments.
THRESHER = [("Gen-tie", "T.TIE", "route"), ("substation", "T.COL", "equipment"), ("Collection lines", "T.COL", "route"),
            ("KCC current route", "X.TIE.1", "route"), ("KCC Sept 2024 route", "X.TIE.1", "superseded_route"),
            ("660 ft allowance", "X.TIE.1", "allowance"), ("CUP corridor", "T.TIE", "permit_area"),
            ("CUP solar array", "T.SITE", "permit_area"), ("", "T.SITE", "equipment")]
SEGMENTS = {
    "SITE": ("Generation, storage or load site", ["C01", "C04", "C06", "C09", "C10", "Z01", "A01", "A02", "G02", "I01"]),
    "COL": ("Collection system and buried lines", ["U01", "U02", "U03", "U04", "E01", "A03"]),
    "TIE": ("Generator tie or transmission line", ["E01", "E02", "E03", "C04", "V02", "A02"]),
    "POI": ("Point of interconnection and grid service", ["G01", "C08", "E01"]),
    "ROAD": ("Roads, access and haul routes", ["T01", "T02", "T03", "C07", "C11"]),
    "WATER": ("Water supply and discharge", ["W01", "W02", "C08"]),
    "MONEY": ("Public finance, incentives and security", ["C13", "C14", "C15", "F01", "F02"]),
}
SPP_STATUS = [("COMMERCIAL OPERATION", "in_service"), ("SUSPENSION", "suspended"),
              ("IA FULLY EXECUTED", "executed"), ("IA PENDING", "pending"), ("STAGE", "study"),
              ("SPECIAL STUDY", "study")]


def fail(msg):
    raise ValueError("Permit map • " + msg)


# Every web address in the map data must be on one of these public source hosts.
# Add a host here only after checking that it is a public record source.
PUBLIC_HOSTS = {
    "barber.ks.gov", "bcg.evergy.com", "energy.usgs.gov", "experience.arcgis.com", "kcc.ks.gov", "oeaaa.faa.gov",
    "opsportal.spp.org", "services7.arcgis.com", "www.eia.gov", "www.energy.gov", "www.kcc.ks.gov",
    "www.kcnonline.com", "www.openstreetmap.org",
}


def unlisted_hosts(text):
    return sorted({h.lower() for h in re.findall(r"https?://([A-Za-z0-9.-]+)", text)} - PUBLIC_HOSTS)


# Spellings seen in the SPP queue export.
COUNTY_ALIAS = {"Burbon": "Bourbon", "Dickenson": "Dickinson", "Lavenworth": "Leavenworth",
                "Neoshoe": "Neosho", "Sedwick": "Sedgwick"}


def county_names(values, known):
    """County names in the source's wording; towns and out-of-state counties are left out."""
    out = []
    for value in values:
        for part in re.split(r"\s*(?:/|,|&|\band\b)\s*", value or ""):
            name = re.sub(r"\s+(?:Counties|County|Cnty|KS)$", "", part.strip())
            name = COUNTY_ALIAS.get(name, name)
            if name not in known and re.search(r"\s(?:Counties|County|Cnty)$", part.strip()):
                # "Beaumont SE Butler Cnty": a town and direction come before the county. Kansas county names are one word.
                name = name.split()[-1]
                name = COUNTY_ALIAS.get(name, name)
            if name in known and name not in out:
                out.append(name)
    return out


def inside(x, y, ring):
    hit = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            hit = not hit
    return hit


def county_check(features):
    """Compare every pin, whatever its type or precision, with the counties its source names.

    Returns (outside, no_county): outside = [(pin id, named counties, county the point lies in, precision)] for points
    outside every county they name; no_county = ids of pins whose source names no Kansas county, so nothing to compare.
    """
    shapes = json.loads((ROOT / "data/wind-map/sources/context-ku_wind.geojson").read_text(encoding="utf-8"))
    shapes = {f["properties"]["NAME"].replace(" County", ""): f["geometry"]["coordinates"][0] for f in shapes["features"]}
    outside, no_county = [], []
    for f in features:
        p, (lon, lat) = f["properties"], f["geometry"]["coordinates"][:2]
        if not p["counties"]:
            no_county.append(p["id"])
        elif not any(inside(lon, lat, shapes[c]) for c in p["counties"]):
            at = next((c for c, ring in shapes.items() if inside(lon, lat, ring)), None)
            outside.append((p["id"], p["counties"], at, p["location_precision"]))
    return outside, no_county


def unlisted_outside(outside):
    """Rows of `outside` that sources/county-exceptions.csv does not state with the same counties.

    A connection point can lie in the next county, so a listed row is expected. A county or town point is never excepted.
    """
    listed = {(r["id"], r["named"], r["point_in"]) for r in read_csv(SRC / "county-exceptions.csv")}
    return [r for r in outside if r[3] in ("county", "town") or (r[0], "/".join(r[1]), r[2] or "") not in listed]


def iso_date(value):
    if not value:
        return True
    try:
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def signed_area(ring):
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:])) / 2


def right_hand(geom):
    """Copy of the geometry with RFC 7946 winding: exterior rings counterclockwise, holes clockwise."""
    def polygon(rings):
        return [r if (signed_area(r) > 0) == (i == 0) else r[::-1] for i, r in enumerate(rings)]
    if geom["type"] == "Polygon":
        return {**geom, "coordinates": polygon(geom["coordinates"])}
    if geom["type"] == "MultiPolygon":
        return {**geom, "coordinates": [polygon(p) for p in geom["coordinates"]]}
    if geom["type"] == "GeometryCollection":
        return {**geom, "geometries": [right_hand(g) for g in geom["geometries"]]}
    return geom


def read_csv(path):
    lines = [l for l in path.read_text(encoding="utf-8").splitlines() if not l.startswith("#")]
    return list(csv.DictReader(lines))


def sections():
    js = (ROOT / "projects/worksheet.js").read_text(encoding="utf-8")
    body = js[js.index("const topics = ["):js.index("const prompts")]
    groups = []
    for m in re.finditer(r'\["([^"\]]+)", \[(.*?)\n    \]\]', body, re.S):
        items = [{"code": c, "title": t, "question": q}
                 for c, t, q in re.findall(r'\["([A-Z]\d\d)", "([^"]+)", "([^"]+)"\]', m.group(2))]
        if items:  # the consolidated criteria (CF) and AGAV/EMC/HAE/THF groups carry no pin sections; ids stay stable
            groups.append({"id": "S%02d" % (len(groups) + 1), "title": m.group(1), "codes": items})
    if not groups or sum(len(g["codes"]) for g in groups) < 50:
        fail("could not read the worksheet sections")
    return groups


def sites():
    out = {r["key"]: {"name": r["name"], "lat": float(r["lat"]), "lon": float(r["lon"]),
                      "kv": int(r["kv"]) if r["kv"] else None} for r in read_csv(SRC / "sites.csv")}
    counties = {r["county"]: (float(r["lat"]), float(r["lon"])) for r in read_csv(SRC / "ks-county-centroids.csv")}
    counties["_places"] = {r["place"]: (float(r["lat"]), float(r["lon"])) for r in read_csv(SRC / "ks-places.csv")}
    return out, counties


def locate(text, county_text, site_table, counties, site_key=None):
    """Return (lat, lon, precision, basis) or None. Longest substation name wins."""
    if site_key:
        s = site_table[site_key]
        return s["lat"], s["lon"], "substation" if s["kv"] else "site", s["name"]
    low = re.sub(r"\s+", " ", (text or "").lower().replace("'s", "").replace("-", " - "))
    # A county named for context ("Neosho Cnty") is not a substation name.
    low = re.sub(r"\b[a-z.]+\s+(?:cnty|county|co\.)(?=\W|$)",
                 lambda m: m.group(0) if m.group(0).strip() in site_table else " ", low)
    hits = sorted((k for k in site_table if re.search(r"\b" + re.escape(k) + r"\b", low)), key=len, reverse=True)
    if hits:
        s = site_table[hits[0]]
        is_line = bool(re.search(r"\bline\b| - | to |\bckt\b|\btap\b", low))
        return s["lat"], s["lon"], "line_endpoint" if is_line else "substation", s["name"]
    names = [c for c in counties if c != "_places"]
    for c in sorted(names, key=len, reverse=True):
        if re.search(r"\b" + re.escape(c.lower()) + r"\b", (county_text or "").lower()):
            lat, lon = counties[c]
            return lat, lon, "county", c + " County"
    town = (county_text or "").strip()
    if town in counties["_places"]:
        lat, lon = counties["_places"][town]
        return lat, lon, "town", town
    return None


def ring_centroid(ring):
    a = cx = cy = 0.0
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        c = x1 * y2 - x2 * y1
        a += c; cx += (x1 + x2) * c; cy += (y1 + y2) * c
    if abs(a) < 1e-15:
        return sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring), 0.0
    return cx / (3 * a), cy / (3 * a), abs(a) / 2


def area_centroid(geoms):
    """Area-weighted centre of polygons, as (lat, lon)."""
    parts = []
    for g in geoms:
        polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"] if g["type"] == "MultiPolygon" else []
        parts += [ring_centroid(p[0]) for p in polys]
    total = sum(w for _, _, w in parts)
    if not parts or not total:
        fail("no polygon area to centre")
    return sum(y * w for _, y, w in parts) / total, sum(x * w for x, _, w in parts) / total


def ford_cases():
    d = json.loads((SRC / "ford-county-cup.geojson").read_text(encoding="utf-8"))
    return {f["properties"]["case"].split()[0]: f for f in d["features"]}, d["metadata"]


def thresher_features():
    d = json.loads((SRC / "thresher-cup-map-v5.geojson").read_text(encoding="utf-8"))
    out = []
    for f in d["features"]:
        name = f["properties"]["name"]
        seg, kind = next((sg, k) for key, sg, k in THRESHER if key.lower() in name.lower())
        out.append({"type": "Feature", "geometry": f["geometry"], "properties": {
            "segment_id": seg, "kind": kind, "name": name, "layer": f["properties"]["layer"],
            "accuracy": f["properties"]["description"] or ("660 ft each side of the traced route, the micro-siting limit in the KCC order"
                                                           if kind == "allowance" else "Not stated in the source"),
            "source": d["metadata"]["source"],
            "evidence": "documented"}})
    return out


def spp_rows(site_table, counties):
    raw = (SRC / "spp-gi-active-ks.csv").read_text(encoding="utf-8").splitlines()
    m = re.search(r"Last Updated On,\s*(\d+)/(\d+)/(\d{4})", raw[0])
    updated = date(int(m.group(3)), int(m.group(1)), int(m.group(2))).isoformat()
    pins, unlocated = [], []
    for r in read_csv(SRC / "spp-gi-active-ks.csv"):
        status = next((v for k, v in SPP_STATUS if k in r["Status"].upper()), "unknown")
        where = locate(r["Substation or Line"], r["Nearest Town or County"], site_table, counties)
        gid = r["Generation Interconnection Number"].strip()
        if not where:
            unlocated.append(gid)
            continue
        cap = r["Capacity"] or r["Nameplate Capacity"]
        kv = re.search(r"(\d{2,3})\s*-?\s*kv", r["Substation or Line"], re.I)
        pins.append({
            "id": "spp-" + re.sub(r"\s+", "-", gid), "type": "spp_interconnection", "segment": "POI",
            "authority": "Southwest Power Pool", "docket": gid,
            "title": f'{gid}: {cap} MW {r["Generation Type"] or r["Fuel Type"]} at {r["Substation or Line"].strip()}',
            "status": status, "status_text": r["Status"].strip(), "counties_text": r["Nearest Town or County"].strip(),
            "capacity_mw": float(cap) if re.fullmatch(r"[\d.]+", cap or "") else None,
            "technology": r["Generation Type"].strip() or r["Fuel Type"].strip(),
            "voltage_kv": int(kv.group(1)) if kv else None, "poi": r["Substation or Line"].strip(),
            "transmission_owner": r["TO at POI"].strip(), "requested": r["Request Received"].strip(),
            "in_service": r["In-Service Date"].strip() or r["Commercial Operation Date"].strip(),
            "evidence": "documented", "as_of": updated,
            "sources": [{"label": "SPP GI active queue export", "url": "https://opsportal.spp.org/Studies/GIActive"}],
            "notes": "The queue does not name the project or developer. Any link to a GCW project needs a separate record.",
            "_where": where,
        })
    return pins, unlocated, updated


def build():
    records = json.loads((ROOT / "data/project-records.json").read_text(encoding="utf-8"))
    projects = {p["id"]: p for p in records["projects"]}
    issues = {i["id"]: i for i in records["issues"]}
    secs = sections()
    codes = {c["code"] for g in secs for c in g["codes"]}
    site_table, counties = sites()
    curated = json.loads((SRC / "curated.json").read_text(encoding="utf-8"))
    ford, ford_meta = ford_cases()
    thresher = thresher_features()
    used_cases = set()
    county_set = {c for c in counties if c != "_places"}
    for row in curated["permits"]:
        for name in row.get("counties", []):
            if name not in county_set:
                fail("unknown county %s in %s" % (name, row["id"]))
        for cand in row.get("candidate_projects", []):
            if cand.get("project") not in projects or not cand.get("basis"):
                fail("bad candidate project in " + row["id"])
    pins = []
    for p in curated["permits"]:
        p = dict(p)
        case = p.pop("ford_case", None)
        area = p.pop("area", None)
        if case:
            f = ford.get(case) or fail("unknown Ford case %s in %s" % (case, p["id"]))
            used_cases.add(case)
            lat, lon = area_centroid([f["geometry"]])
            where = (lat, lon, "permit_area", "Ford County GIS, case " + f["properties"]["case"])
            p.setdefault("sources", []).append({"label": "Ford County zoning map, case " + case, "url": ford_meta["map"]})
            p["ford_gis"] = {k: f["properties"][k] for k in ("zoning_board_date", "zoning_board_result", "bocc_date", "bocc_result")}
        elif area:
            geoms = [t["geometry"] for t in thresher if t["properties"]["segment_id"] == area and t["properties"]["kind"] == "permit_area"]
            lat, lon = area_centroid(geoms)
            where = (lat, lon, "permit_area", "Centre of the CUP land in the hearing notice (8/7/2026)")
        elif p.get("site"):
            where = locate("", ", ".join(p["counties"]), site_table, counties, p.pop("site"))
        else:
            where = locate(p.get("poi", ""), ", ".join(p["counties"]), site_table, counties)
        p["_where"] = where
        p.setdefault("as_of", curated["as_of"])
        srcs = list(p.get("sources", []))
        for f in p.get("findings", []):
            srcs.append({"label": "GCW finding " + f, "url": "../projects/#" + f})
        p["sources"] = srcs
        pins.append(p)
    for case, f in ford.items():
        if case in used_cases:
            continue
        fp = f["properties"]
        status = FORD_STATUS.get(fp["bocc_result"]) or ("under_review" if fp["zoning_board_result"] else "filed")
        lat, lon = area_centroid([f["geometry"]])
        pins.append({"id": "ford-" + case, "type": "county_land_use", "segment": "SITE",
                     "authority": "Ford County Commission", "docket": case, "title": "Ford County conditional use: " + fp["case"],
                     "status": status, "status_date": fp["bocc_date"] or fp["zoning_board_date"], "counties": ["Ford"],
                     "evidence": "documented", "as_of": ford_meta["fetched"],
                     "sources": [{"label": "Ford County zoning map, case " + case, "url": ford_meta["map"]}],
                     "ford_gis": {k: fp[k] for k in ("zoning_board_date", "zoning_board_result", "bocc_date", "bocc_result")},
                     "notes": fp["notes"], "_where": (lat, lon, "permit_area", "Ford County GIS, case " + fp["case"])})
    wind_lines = (SRC / "uswtdb-ks-projects.csv").read_text(encoding="utf-8").splitlines()
    wind_date = re.search(r"fetched (\d{4}-\d{2}-\d{2})", wind_lines[0]).group(1)
    for w in read_csv(SRC / "uswtdb-ks-projects.csv"):
        if w["project"].startswith("unknown") or not int(w["asn_count"]):
            continue
        name = w["project"][:-1] if w["project"].endswith(")") and "(" not in w["project"] else w["project"]
        span = w["asn_first_year"] if w["asn_first_year"] == w["asn_last_year"] else f'{w["asn_first_year"]}–{w["asn_last_year"]}'
        cand = WIND_CANDIDATES.get(w["project"])
        pins.append({
            "id": "faa-" + re.sub(r"[^a-z0-9]+", "-", (w["project"] + " " + w["year"]).lower()).strip("-"),
            "type": "faa_determination", "segment": "SITE", "authority": "Federal Aviation Administration",
            "title": f'{name}: {w["turbines"]} turbines, {w["asn_count"]} FAA aeronautical studies ({span})',
            "status": "in_service", "status_date": None, "counties": w["counties"].split("; "),
            "capacity_mw": float(w["capacity_mw"]) if w["capacity_mw"] else None, "technology": "Wind",
            "candidate_projects": [{"project": cand[0], "basis": cand[1]}] if cand else [],
            "evidence": "documented", "as_of": wind_date,
            "sources": [{"label": "U.S. Wind Turbine Database", "url": "https://energy.usgs.gov/uswtdb/"},
                        {"label": "FAA obstruction evaluations (search by ASN)", "url": "https://oeaaa.faa.gov/oeaaa/external/portal.jsp"}],
            "notes": f'Year online {w["year"] or "unknown"}; tallest tip {w["max_tip_m"] or "unknown"} m. ASNs are as the database lists them; a later ASN year can mean a re-study or repowering.',
            "_where": (float(w["lat"]), float(w["lon"]), "site", "Mean position of the project's turbines (USWTDB)")})
    eia_lines = (SRC / "eia860m-ks.csv").read_text(encoding="utf-8").splitlines()
    eia_month = re.search(r"Inventory, (\w+ \d{4})", eia_lines[0]).group(1)
    eia_date = re.search(r"on (\d{4}-\d{2}-\d{2})", eia_lines[0]).group(1)
    plants = {}
    for r in read_csv(SRC / "eia860m-ks.csv"):
        if r["sheet"] not in ("Planned", "Canceled or Postponed"):
            continue
        key = (r["sheet"], r["Plant ID"], r["Technology"])
        g = plants.setdefault(key, {"r": r, "mw": 0.0, "units": 0})
        g["mw"] += float(r["Nameplate Capacity (MW)"] or 0)
        g["units"] += 1
    for (sheet, pid, tech), g in sorted(plants.items()):
        r = g["r"]
        code = r["Status"].split(" ")[0] if r["Status"] else ""
        status = "withdrawn" if sheet != "Planned" else EIA_STATUS.get(code, "unknown")
        cand = EIA_CANDIDATES.get(r["Plant Name"])
        when = f'{r["Planned Operation Month"]}/{r["Planned Operation Year"]}' if r["Planned Operation Year"] else "no date"
        pins.append({
            "id": "eia-" + pid + "-" + re.sub(r"[^a-z0-9]+", "-", tech.lower()).strip("-") + ("-canceled" if sheet != "Planned" else ""),
            "type": "eia_planned", "segment": "SITE", "authority": "U.S. Energy Information Administration (reported by the owner)",
            "docket": "EIA plant " + pid,
            "title": f'{r["Plant Name"]}: {round(g["mw"], 1)} MW {tech} ({r["Entity Name"]})',
            "status": status, "status_date": None, "status_text": r["Status"] or sheet,
            "counties": [r["County"]], "capacity_mw": round(g["mw"], 1), "technology": tech,
            "in_service": when if sheet == "Planned" else None,
            "candidate_projects": [{"project": cand[0], "basis": cand[1]}] if cand else [],
            "evidence": "documented", "as_of": eia_date,
            "sources": [{"label": f"EIA-860M, {eia_month}", "url": "https://www.eia.gov/electricity/data/eia860m/"}],
            "notes": ("Listed by EIA as canceled or postponed. " if sheet != "Planned" else "") +
                     f'{g["units"]} generator row(s). EIA status is what the owner reported, not a permit decision.',
            "_where": (float(r["Latitude"]), float(r["Longitude"]), "site", "Plant coordinates reported to EIA")})
    spp, unlocated, spp_date = spp_rows(site_table, counties)
    pins += spp

    feats, seen = [], set()
    for p in pins:
        if p["id"] in seen:
            fail("duplicate id " + p["id"])
        seen.add(p["id"])
        if p["status"] not in STATUS or p["type"] not in TYPES or p["evidence"] not in EVIDENCE:
            fail("bad status, type or evidence in " + p["id"])
        if p.get("project") and p["project"] not in projects:
            fail("unknown project in " + p["id"])
        for f in p.get("findings", []):
            if f not in issues:
                fail("unknown finding %s in %s" % (f, p["id"]))
        if p["segment"] not in SEGMENTS:
            fail("unknown segment in " + p["id"])
        lat, lon, precision, basis = p.pop("_where") or fail("no location for " + p["id"])
        if not (BBOX[0] <= lat <= BBOX[1] and BBOX[2] <= lon <= BBOX[3]):
            fail("outside Kansas: " + p["id"])
        for s in p.get("sources", []):
            url = s.get("url")
            if not s.get("label") or url is None:
                fail("source needs a label and a url field: " + p["id"])
            if url.startswith("../projects/#"):
                if url.split("#", 1)[1] not in issues:
                    fail("source links an unknown finding: " + p["id"])
            elif url and not url.startswith("https://"):
                fail("source must be https: " + p["id"])
        if not p.get("sources"):
            fail("no source for " + p["id"])
        if not re.fullmatch(r"[A-Za-z0-9._-]+", p["id"]):
            fail("id is not safe for a link: " + p["id"])
        for key in ("status_date", "deadline", "as_of"):
            if not iso_date(p.get(key)):
                fail("%s must be YYYY-MM-DD in %s" % (key, p["id"]))
        pid = p.get("project")
        raw_counties = p.get("counties") or [p.get("counties_text", "")]
        names = county_names(raw_counties, county_set)
        raw_text = "; ".join(c for c in raw_counties if c)
        props = {
            "id": p["id"], "layer": "request" if p["status"] in REQUEST_STATUSES else "permit",
            "type": p["type"], "type_label": TYPES[p["type"]], "authority": p["authority"],
            "docket": p.get("docket"), "title": p["title"], "status": p["status"],
            "status_label": STATUS[p["status"]], "status_date": p.get("status_date"), "deadline": p.get("deadline"),
            "project_id": pid, "project_name": projects[pid]["name"] if pid else None,
            "segment_id": (f"{pid}.{p['segment']}" if pid else p["segment"]) + (f".{p['part']}" if p.get("part") else ""),
            "segment": p["segment"], "sections": sorted(set(SEGMENTS[p["segment"]][1]) | {f.split("-", 1)[1] for f in p.get("findings", []) if "-" in f}),
            "findings": p.get("findings", []), "candidate_projects": p.get("candidate_projects", []),
            "counties": names, "county_text": raw_text if raw_text != "; ".join(names) else None,
            "capacity_mw": p.get("capacity_mw"), "technology": p.get("technology"),
            "voltage_kv": p.get("voltage_kv"), "poi": p.get("poi"),
            "transmission_owner": p.get("transmission_owner"), "requested": p.get("requested"),
            "in_service": p.get("in_service"), "source_status": p.get("status_text"),
            "location_precision": precision, "location_label": PRECISION[precision], "location_basis": basis,
            "evidence": p["evidence"], "as_of": p["as_of"], "sources": p.get("sources", []), "notes": p.get("notes", ""),
            "county_gis": p.get("ford_gis"),
        }
        for c in props["sections"]:
            if c not in codes:
                fail("unknown section code " + c)
        feats.append({"type": "Feature", "id": p["id"],
                      "geometry": {"type": "Point", "coordinates": [round(lon, 5), round(lat, 5)]},
                      "properties": props})
    feats.sort(key=lambda f: (f["properties"]["project_id"] is None, f["properties"]["project_id"] or "", f["id"]))
    meta = {
        "schema": "gcw-permit-map-v1", "as_of": records["reviewed"], "spp_queue_as_of": spp_date, "wind_as_of": wind_date, "eia_month": eia_month,
        "counts": {"pins": len(feats), "permit": sum(f["properties"]["layer"] == "permit" for f in feats),
                   "request": sum(f["properties"]["layer"] == "request" for f in feats),
                   "unlocated_spp": len(unlocated)},
        "unlocated_spp": unlocated,
        "statuses": STATUS, "types": TYPES, "precision": PRECISION,
        "attribution": ["Substation and plant points (c) OpenStreetMap contributors, ODbL 1.0",
                        "County and town points: U.S. Census Bureau 2024 Gazetteer",
                        "Wind projects and FAA study numbers: U.S. Wind Turbine Database (USGS, public domain)",
                        "County permit areas: Ford County GIS",
                        "Planned and canceled generators: EIA-860M (U.S. Energy Information Administration)",
                        "Interconnection queue: Southwest Power Pool GI active queue export"],
    }
    geo = {"type": "FeatureCollection", "metadata": meta, "features": feats}
    routes = list(thresher)
    for case, f in ford.items():
        pin = next((x for x in feats if x["properties"]["docket"] == case or x["properties"]["location_basis"].endswith(f["properties"]["case"])), None)
        seg = pin["properties"]["segment_id"] if pin else "SITE"
        routes.append({"type": "Feature", "geometry": f["geometry"], "properties": {
            "segment_id": seg, "kind": "permit_area", "name": f["properties"]["case"], "layer": "Ford County GIS conditional use",
            "accuracy": "As drawn by Ford County GIS", "source": ford_meta["map"], "evidence": "documented",
            "pin": pin["id"] if pin else None}})
    for r in routes:
        sid = r["properties"]["segment_id"]
        if sid.split(".")[0] in projects and sid.split(".")[1] not in SEGMENTS:
            fail("unknown segment " + sid)
    routes = [{**r, "geometry": right_hand(r["geometry"])} for r in routes]
    route_geo = {"type": "FeatureCollection", "metadata": {
        "schema": "gcw-permit-map-v1", "note": "Lines and areas for analysis segments. Not pins. Accuracy is stated per feature.",
        "kinds": {"route": "Line traced from an exhibit", "superseded_route": "Earlier approved route, kept for comparison",
                  "allowance": "Area the permit lets the route move within", "permit_area": "Land covered by the permit",
                  "equipment": "Equipment read from the applicant's sheet"}}, "features": routes}
    segs = []
    for pid, proj in projects.items():
        for key, (label, sec) in SEGMENTS.items():
            segs.append({"id": f"{pid}.{key}", "project_id": pid, "project_name": proj["name"], "segment": key,
                         "label": label, "sections": sec,
                         "findings": sorted(i for i in issues if i.startswith(pid + "-") and i.split("-")[1] in sec),
                         "pins": [f["id"] for f in feats if f["properties"]["segment_id"].split(".")[:2] == [pid, key]],
                         "routes": sum(1 for r in routes if r["properties"]["segment_id"].split(".")[:2] == [pid, key])})
    out = {
        "permits.geojson": json.dumps(geo, ensure_ascii=False, indent=1) + "\n",
        "routes.geojson": json.dumps(route_geo, ensure_ascii=False, separators=(",", ":")) + "\n",
        "segments.json": json.dumps({"schema": "gcw-permit-map-v1", "segment_types": {k: v[0] for k, v in SEGMENTS.items()},
                                     "segments": segs}, ensure_ascii=False, indent=1) + "\n",
        "sections.json": json.dumps({"schema": "gcw-permit-map-v1", "source": "projects/worksheet.js",
                                     "sections": secs}, ensure_ascii=False, indent=1) + "\n",
    }
    for name, text in out.items():
        hosts = unlisted_hosts(text)
        if hosts:
            fail("link host not on the public source list in %s: %s" % (name, ", ".join(hosts)))
    return out, meta


def main():
    out, meta = build()
    stale = [n for n, text in out.items() if not (DIR / n).exists() or (DIR / n).read_text(encoding="utf-8") != text]
    if "--check" in sys.argv:
        if stale:
            sys.exit("permit map data is stale: " + ", ".join(stale) + " (run scripts/permit_map.py)")
        return
    for n in stale:
        (DIR / n).write_text(out[n], encoding="utf-8")
    print(json.dumps(meta["counts"]), "written:", ", ".join(stale) or "none")
    outside, no_county = county_check(json.loads(out["permits.geojson"])["features"])
    new = unlisted_outside(outside)
    print(f"county check: {len(outside)} pins outside the county their source names, {len(outside) - len(new)} listed in "
          f"county-exceptions.csv; {len(no_county)} pins name no Kansas county (not compared): {', '.join(no_county)}")
    for i, names, at, precision in new:
        print(f"REVIEW {i}: source names {'/'.join(names)}, {precision} point is in {at}")


if __name__ == "__main__":
    main()
