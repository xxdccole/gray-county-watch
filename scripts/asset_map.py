"""Build the transmission, grid-request and other-record layers of the Kansas energy map.

Purpose: write data/wind-map/ks-assets.geojson and ks-assets.js (window.KS_ASSETS) for projects/wind-map.html.
Every feature names its project and its sublayer, so the page can show it inside that project's layer.
Usage: python scripts/asset_map.py   (no network; reads data/permit-map/*.geojson built by scripts/permit_map.py)
Stamp: [R3 claude-opus-5-5 2026-12-22]

Included
- Grain Belt Express Phase 1 HVDC main line, traced from the DOE final EIS overview map (scripts/trace_gbe_hvdc.py).
- Grain Belt Express: KCC-approved Meade-Dodge City 345 kV AC collector route (current and September 2024 routes,
  660 ft allowance) from the Thresher CUP map, plus the KCC siting records. This is the line Thresher would tie into.
- County permit areas and sites from Ford County GIS (Mako Wind, substations, data center) and other site-level records.
- EIA-860M planned or recent plants of every fuel at their EIA plant location.
- KCC transmission siting records at their substation ends.
- SPP grid connection requests of every fuel, drawn at the substation or line where they would connect (not the site).
Not included: records located only to a county or town (no point to draw), FAA summary pins (the turbines are drawn),
and anything already in the wind or solar layers (Thresher Solar and Boot Hill land, USGS arrays and turbines).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PM = ROOT / "data" / "permit-map"
WM = ROOT / "data" / "wind-map"
SEGMENT_PROJECT = {"X": "Grain Belt Express", "M": "Mako Wind", "F": "Stellar Forge"}
ROUTE_SUB = {"route": "KCC-approved route (current)", "allowance": "660 ft route allowance",
             "superseded_route": "KCC September 2024 route (superseded)", "permit_area": "County permit area"}
DRAWABLE = {"site", "permit_area", "substation", "line_endpoint"}
CATS = {"grid": "Grid connection requests (at the connection point, not the site)",
        "line": "Transmission lines and routes",
        "permit": "County and state permit records",
        "plant": "Other planned or recent power plants (EIA)"}


def clean_permit(s):
    s = re.sub(r"^Ford County conditional use:\s*", "", s or "")
    return re.sub(r"^ZC\d{4}-\d+\s*", "", s).replace(" Updated Development Plan", "").strip()


def tech_word(t):
    t = (t or "").lower()
    return ("storage" if "battery" in t or "storage" in t else "solar" if "solar" in t else "wind" if "wind" in t
            else "gas or thermal" if "thermal" in t or "gas" in t else "hybrid" if "hybrid" in t else t or "other")


def build():
    feats = []
    routes = json.loads((PM / "routes.geojson").read_text(encoding="utf-8"))
    for f in routes["features"]:
        q = f["properties"]
        seg = q.get("segment_id") or ""
        head = seg.split(".")[0]
        if head in ("T", "O"):  # Thresher Solar and Boot Hill: solar layer
            continue
        if seg == "SITE":
            name = clean_permit(q.get("name"))
        else:
            name = SEGMENT_PROJECT.get(head)
        if not name:
            continue
        sub = ROUTE_SUB.get(q.get("kind"), q.get("kind") or "Record")
        if head == "X":
            sub = "Meade-Dodge City 345 kV AC collector: " + sub
        feats.append({"type": "Feature", "geometry": f["geometry"],
                      "properties": {"project": name, "sub": sub, "cat": "line" if head == "X" else "permit",
                                     "detail": q.get("name"), "basis": (q.get("source") or "")[:200],
                                     "precision": "drawn from source map"}})
    trace = PM / "sources" / "gbe-hvdc-feis-trace.geojson"
    if trace.exists():  # scripts/trace_gbe_hvdc.py
        t = json.loads(trace.read_text(encoding="utf-8"))
        feats.append({"type": "Feature",
                      "geometry": {"type": "MultiLineString", "coordinates": [f["geometry"]["coordinates"] for f in t["features"]]},
                      "properties": {"project": "Grain Belt Express", "sub": "Phase 1 HVDC main line: traced from DOE final EIS map",
                                     "cat": "line", "detail": "Proposed +/-600 kV HVDC line, Ford County, Kansas to Callaway County, Missouri",
                                     "basis": f"{t['source_title']} (DOE/EIS-0554, July 2025), PDF page {t['source_page']}: {t['source']}",
                                     "precision": "traced from a 1:2,300,000 PDF map; about +/- 1 km, not a survey"}})
    permits = json.loads((PM / "permits.geojson").read_text(encoding="utf-8"))
    for f in permits["features"]:
        q = f["properties"]
        if not f.get("geometry") or q.get("location_precision") not in DRAWABLE:
            continue
        t = q["type"]
        if t == "faa_determination" or q["id"] in ("O-county", "T-county", "eia-70366-batteries", "eia-69631-solar-photovoltaic"):
            continue
        title = q.get("title") or q["id"]
        prec = q.get("location_label") or q.get("location_precision")
        if t == "spp_interconnection":
            num = title.split(":")[0]
            proj, sub, cat = f"{num} ({tech_word(q.get('technology'))})", "Grid connection point", "grid"
        elif t == "eia_planned":
            proj = title.split(":")[0]
            sub, cat = "Plant location (EIA)", "plant"
            if "canceled" in q["id"]:
                sub = "Plant location (EIA, canceled or postponed)"
        elif t == "kcc_siting":
            proj, sub, cat = title, "Line end (substation)", "line"
            if "Grain Belt" in title:
                proj, sub = "Grain Belt Express", "KCC siting record: " + title
        else:
            proj = clean_permit(q.get("project_name") or title).replace(" county filings", "")
            sub, cat = "County permit record", "permit"
        feats.append({"type": "Feature", "geometry": f["geometry"],
                      "properties": {"project": proj, "sub": sub, "cat": cat, "detail": title,
                                     "status": q.get("status_label"), "date": q.get("status_date"),
                                     "mw": q.get("capacity_mw"), "tech": q.get("technology"),
                                     "precision": prec, "id": q["id"]}})
    feats.sort(key=lambda f: (f["properties"]["project"], f["properties"]["sub"], f["properties"].get("id") or ""))
    return feats


def main() -> int:
    feats = build()
    meta = json.loads((WM / "sources" / "SOURCES.json").read_text(encoding="utf-8"))
    out = {"type": "FeatureCollection", "name": "gcw-ks-assets-v1", "generated": meta["as_of"], "cats": CATS,
           "sources": {"routes": "data/permit-map/routes.geojson", "records": "data/permit-map/permits.geojson"},
           "features": feats}
    text = json.dumps(out, separators=(",", ":"))
    (WM / "ks-assets.geojson").write_text(text + "\n", encoding="utf-8")
    (WM / "ks-assets.js").write_text("window.KS_ASSETS=" + text + ";\n", encoding="utf-8")
    from collections import Counter
    print(len(feats), "features", dict(Counter(f["properties"]["cat"] for f in feats)),
          len({f["properties"]["project"] for f in feats}), "projects")
    return 0


if __name__ == "__main__":
    sys.exit(main())
