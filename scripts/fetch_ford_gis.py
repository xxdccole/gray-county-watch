"""Fetch Ford County's published conditional-use permit areas for energy, transmission and data cases.

Usage: python -B scripts/fetch_ford_gis.py   (network; writes data/permit-map/sources/ford-county-cup.geojson)
Source: Ford County GIS ArcGIS Online feature services (the layers behind the county's public Zoning Map,
experience.arcgis.com/experience/dd828e7f486b41aebe5a6dd3c934504f). Result codes use the layer's own domain.
Only energy, transmission and data-center cases are kept; street addresses are dropped.
[R3 claude-opus-5-5 2026-12-21]
"""
import json
import re
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/permit-map/sources/ford-county-cup.geojson"
BASE = "https://services7.arcgis.com/QfD34vvHtHcH5kGh/arcgis/rest/services"
LAYERS = ["Conditional_Use__view/FeatureServer/0", "ConditionalUse2025_view/FeatureServer/0",
          "Conditional_Use_2026_view/FeatureServer/1", "Conditional_Use_2027_view/FeatureServer/0"]
KEEP = re.compile(r"wind|solar|substation|storage|battery|energy|electric|transmission|data center|generat|power", re.I)
CODES = {"1": "Approve", "2": "Deny", "3": "Returned", "4": "Tabled"}


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "gray-county-watch permit map"})
    return json.loads(urllib.request.urlopen(req, timeout=120).read())


def day(ms):
    if ms in (None, ""):
        return None
    if isinstance(ms, str):
        return ms[:10]
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).date().isoformat()


def main():
    feats, seen = [], set()
    for layer in LAYERS:
        q = urllib.parse.urlencode({"where": "1=1", "outFields": "*", "returnGeometry": "true",
                                    "outSR": "4326", "f": "geojson"})
        data = get(f"{BASE}/{layer}/query?{q}")
        for f in data.get("features", []):
            p = f["properties"]
            case = (p.get("CaseNumber") or "").strip()
            if not KEEP.search(case) or case in seen:
                continue
            seen.add(case)
            feats.append({"type": "Feature", "geometry": f["geometry"], "properties": {
                "case": case, "layer": layer.split("/")[0],
                "application_date": day(p.get("ApplicationDate")),
                "zoning_board_date": day(p.get("ZoningBoardDate")),
                "zoning_board_result": CODES.get(str(p.get("ZoneBoardResults")), None),
                "bocc_date": day(p.get("BOCCDate")),
                "bocc_result": CODES.get(str(p.get("BOCCResults")), None),
                "section_township_range": (p.get("SectionTownshipRange") or "").strip(),
                "notes": (p.get("Notes") or "").strip()}})
    out = {"type": "FeatureCollection", "metadata": {
        "source": BASE, "map": "https://experience.arcgis.com/experience/dd828e7f486b41aebe5a6dd3c934504f",
        "fetched": datetime.now(timezone.utc).date().isoformat(), "layers": LAYERS,
        "filter": KEEP.pattern, "note": "Result codes from the layers' coded-value domains. Street addresses dropped."},
        "features": sorted(feats, key=lambda f: f["properties"]["case"])}
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(len(feats), "cases:", ", ".join(f["properties"]["case"] for f in out["features"]))


if __name__ == "__main__":
    main()
