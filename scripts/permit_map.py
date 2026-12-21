"""Build the Kansas permit map data: one pin per permit, decision or interconnection request.

Usage: python -B scripts/permit_map.py [--check]
Inputs (data/permit-map/sources/): curated.json, spp-gi-active-ks.csv, sites.csv,
ks-county-centroids.csv; data/project-records.json; projects/worksheet.js (analysis sections).
Outputs (data/permit-map/): permits.geojson, segments.json, sections.json.
Rules only, no network. A pin never claims more precision than its source: a substation
point marks the substation, a county point marks the county.
[R3 claude-opus-5-5 2026-12-20]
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
    "executed": "Agreement executed", "in_service": "In service", "study": "In study",
    "pending": "Agreement pending", "suspended": "Suspended", "withdrawn": "Withdrawn",
    "unknown": "Not yet identified",
}
TYPES = {
    "county_land_use": "County land-use permit", "county_agreement": "County agreement",
    "road_vacation": "Road vacation", "kcc_siting": "KCC transmission siting permit",
    "spp_interconnection": "SPP generator interconnection", "spp_service_agreement": "SPP service agreement",
}
# Layer "permit" = a decision or signed agreement; "request" = still in study or awaiting signature.
REQUEST_STATUSES = {"study", "pending", "filed", "under_review", "unknown"}
EVIDENCE = {"documented", "calculation", "inference", "proposed", "unresolved"}
PRECISION = {
    "site": "Mapped facility (OpenStreetMap)",
    "substation": "Point of interconnection substation (OpenStreetMap)",
    "line_endpoint": "One end of the line named as the point of interconnection",
    "county": "County internal point; exact site not mapped",
}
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
        groups.append({"id": "S%02d" % (len(groups) + 1), "title": m.group(1), "codes": items})
    if not groups or sum(len(g["codes"]) for g in groups) < 50:
        fail("could not read the worksheet sections")
    return groups


def sites():
    out = {r["key"]: {"name": r["name"], "lat": float(r["lat"]), "lon": float(r["lon"]),
                      "kv": int(r["kv"]) if r["kv"] else None} for r in read_csv(SRC / "sites.csv")}
    counties = {r["county"]: (float(r["lat"]), float(r["lon"])) for r in read_csv(SRC / "ks-county-centroids.csv")}
    return out, counties


def locate(text, county_text, site_table, counties, site_key=None):
    """Return (lat, lon, precision, basis) or None. Longest substation name wins."""
    if site_key:
        s = site_table[site_key]
        return s["lat"], s["lon"], "substation" if s["kv"] else "site", s["name"]
    low = re.sub(r"\s+", " ", (text or "").lower().replace("'s", "").replace("-", " - "))
    hits = sorted((k for k in site_table if re.search(r"\b" + re.escape(k) + r"\b", low)), key=len, reverse=True)
    if hits:
        s = site_table[hits[0]]
        is_line = bool(re.search(r"\bline\b| - | to |\bckt\b|\btap\b", low))
        return s["lat"], s["lon"], "line_endpoint" if is_line else "substation", s["name"]
    for c in sorted(counties, key=len, reverse=True):
        if re.search(r"\b" + re.escape(c.lower()) + r"\b", (county_text or "").lower()):
            lat, lon = counties[c]
            return lat, lon, "county", c + " County"
    return None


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
            "id": "spp-" + gid, "type": "spp_interconnection", "segment": "POI",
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
    pins = []
    for p in curated["permits"]:
        p = dict(p)
        where = locate("", ", ".join(p["counties"]), site_table, counties, p.pop("site", None)) if p.get("site") \
            else locate(p.get("poi", ""), ", ".join(p["counties"]), site_table, counties)
        p["_where"] = where
        p.setdefault("as_of", curated["as_of"])
        srcs = list(p.get("sources", []))
        for f in p.get("findings", []):
            srcs.append({"label": "GCW finding " + f, "url": "../projects/#" + f})
        p["sources"] = srcs
        pins.append(p)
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
            if s["url"] and not (s["url"].startswith("https://") or s["url"].startswith("../projects/#")):
                fail("source must be https: " + p["id"])
        pid = p.get("project")
        props = {
            "id": p["id"], "layer": "request" if p["status"] in REQUEST_STATUSES else "permit",
            "type": p["type"], "type_label": TYPES[p["type"]], "authority": p["authority"],
            "docket": p.get("docket"), "title": p["title"], "status": p["status"],
            "status_label": STATUS[p["status"]], "status_date": p.get("status_date"), "deadline": p.get("deadline"),
            "project_id": pid, "project_name": projects[pid]["name"] if pid else None,
            "segment_id": (f"{pid}.{p['segment']}" if pid else p["segment"]) + (f".{p['part']}" if p.get("part") else ""),
            "segment": p["segment"], "sections": SEGMENTS[p["segment"]][1],
            "findings": p.get("findings", []), "candidate_projects": p.get("candidate_projects", []),
            "counties": p.get("counties") or [p.get("counties_text", "")],
            "capacity_mw": p.get("capacity_mw"), "technology": p.get("technology"),
            "voltage_kv": p.get("voltage_kv"), "poi": p.get("poi"),
            "transmission_owner": p.get("transmission_owner"), "requested": p.get("requested"),
            "in_service": p.get("in_service"), "source_status": p.get("status_text"),
            "location_precision": precision, "location_label": PRECISION[precision], "location_basis": basis,
            "evidence": p["evidence"], "as_of": p["as_of"], "sources": p.get("sources", []), "notes": p.get("notes", ""),
        }
        for c in props["sections"]:
            if c not in codes:
                fail("unknown section code " + c)
        feats.append({"type": "Feature", "id": p["id"],
                      "geometry": {"type": "Point", "coordinates": [round(lon, 5), round(lat, 5)]},
                      "properties": props})
    feats.sort(key=lambda f: (f["properties"]["project_id"] is None, f["properties"]["project_id"] or "", f["id"]))
    meta = {
        "schema": "gcw-permit-map-v1", "as_of": records["reviewed"], "spp_queue_as_of": spp_date,
        "counts": {"pins": len(feats), "permit": sum(f["properties"]["layer"] == "permit" for f in feats),
                   "request": sum(f["properties"]["layer"] == "request" for f in feats),
                   "unlocated_spp": len(unlocated)},
        "unlocated_spp": unlocated,
        "statuses": STATUS, "types": TYPES, "precision": PRECISION,
        "attribution": ["Substation and plant points (c) OpenStreetMap contributors, ODbL 1.0",
                        "County points: U.S. Census Bureau 2024 Gazetteer",
                        "Interconnection queue: Southwest Power Pool GI active queue export"],
    }
    geo = {"type": "FeatureCollection", "metadata": meta, "features": feats}
    segs = []
    for pid, proj in projects.items():
        for key, (label, sec) in SEGMENTS.items():
            segs.append({"id": f"{pid}.{key}", "project_id": pid, "project_name": proj["name"], "segment": key,
                         "label": label, "sections": sec,
                         "findings": sorted(i for i in issues if i.startswith(pid + "-") and i.split("-")[1] in sec),
                         "pins": [f["id"] for f in feats if f["properties"]["segment_id"].split(".")[:2] == [pid, key]]})
    out = {
        "permits.geojson": json.dumps(geo, ensure_ascii=False, indent=1) + "\n",
        "segments.json": json.dumps({"schema": "gcw-permit-map-v1", "segment_types": {k: v[0] for k, v in SEGMENTS.items()},
                                     "segments": segs}, ensure_ascii=False, indent=1) + "\n",
        "sections.json": json.dumps({"schema": "gcw-permit-map-v1", "source": "projects/worksheet.js",
                                     "sections": secs}, ensure_ascii=False, indent=1) + "\n",
    }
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


if __name__ == "__main__":
    main()
