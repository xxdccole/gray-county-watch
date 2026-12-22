"""Fetch context layers for the Kansas energy map from public ArcGIS services, clipped to a Kansas envelope.

Purpose: existing transmission lines (HIFLD), airports, military training routes and special use airspace (FAA
Aeronautical Information Services open data), lesser prairie-chicken estimated occupied range (WAFWA Interstate Working
Group), whooping crane sighting probability corridors (Kansas Biological Survey, Kansas Natural Resource Planner).
Writes data/wind-map/sources/context-<name>.geojson. scripts/context_map.py builds the page layer from these files.
Usage: python scripts/fetch_context_layers.py [name ...]
Stamp: [R3 claude-opus-5-5 2026-12-22]
"""
from __future__ import annotations

import json
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "wind-map" / "sources"
KS = "-102.06,36.99,-94.58,40.01"
KU = "https://services2.arcgis.com/ZOdjAzAQ2B0f85zi/arcgis/rest/services/"  # KU Kansas Energy Transition Atlas
FAA = "https://services6.arcgis.com/ssFJjBXIUyZDrSYZ/arcgis/rest/services/"
LAYERS = {
    "transmission": (
        "https://services1.arcgis.com/Hp6G80Pky0om7QvQ/arcgis/rest/services/Electric_Power_Transmission_Lines/FeatureServer/0",
        "VOLTAGE >= 115", "OWNER,VOLTAGE,VOLT_CLASS,STATUS,SUB_1,SUB_2,SOURCEDATE", 0.0004),
    "airports": (FAA + "US_Airport/FeatureServer/0", "STATE = 'KS' OR STATE = 'Kansas'",
                 "IDENT,NAME,TYPE_CODE,SERVCITY,PRIVATEUSE,MIL_CODE,IAPEXISTS,OPERSTATUS,ELEVATION", None),
    "mtr": (FAA + "MTRSegment/FeatureServer/0", "1=1",
            "IDENT,NAME,MTR_TYPE,ROUTETYPE,UPPER_VAL,UPPER_UOM,LOWER_VAL,LOWER_UOM,WIDTHLEFT,WIDTHRIGHT", 0.0004),
    "sua": (FAA + "Special_Use_Airspace/FeatureServer/0", "1=1",
            "NAME,TYPE_CODE,UPPER_DESC,UPPER_VAL,UPPER_UOM,LOWER_DESC,LOWER_VAL,LOWER_UOM,CONT_AGENT,TIMESOFUSE", 0.0005),
    "ku_wind": (KU + "Legal_Policy_Regulations/FeatureServer/1", "1=1", "*", 0.002),
    "ku_solar": (KU + "KansasSolarRegulations_E/FeatureServer/0", "1=1", "*", 0.002),
    "tallgrass": (KU + "TallgrassPrairieHeartland/FeatureServer/1", "1=1", "Name,Link", 0.002),
    "lepc": ("https://ags.wafwa-gis.org/arcgis/rest/services/SGP-CHAT/LPC_EOR/FeatureServer/1", "1=1", "*", 0.001),
}
WHCR = "https://www.sciencebase.gov/catalog/file/get/5a314a72e4b08e6a89d707e0?facet=WHCR_corridors"


def whcr():
    """USGS whooping crane migration corridors (Albers shapefile) -> WGS84, corridor polygons only (CL == NA)."""
    import io
    import tempfile
    import zipfile

    import shapefile  # pyshp
    from pyproj import Transformer
    z = zipfile.ZipFile(io.BytesIO(urllib.request.urlopen(WHCR, timeout=180).read()))
    with tempfile.TemporaryDirectory() as td:
        z.extractall(td)
        base = next(Path(td).glob("*.shp")).with_suffix("")
        t = Transformer.from_crs(base.with_suffix(".prj").read_text(), "EPSG:4326", always_xy=True)
        r = shapefile.Reader(str(base))
        names = [f[0] for f in r.fields[1:]]

        def tr(c):
            if isinstance(c[0], (int, float)):
                x, y = t.transform(c[0], c[1])
                return [round(x, 5), round(y, 5)]
            return [tr(i) for i in c]
        feats = []
        for sr in r.shapeRecords():
            props = dict(zip(names, sr.record))
            if props.get("CL") != "NA":
                continue
            g = sr.shape.__geo_interface__
            feats.append({"type": "Feature", "geometry": {"type": g["type"], "coordinates": tr(g["coordinates"])},
                          "properties": {"corridor_pct": int(props["Corridor"])}})
        r.close()
    return feats


def query(url, where, fields, offset):
    feats, start = [], 0
    while True:
        p = {"where": where, "outFields": fields, "geometry": KS, "geometryType": "esriGeometryEnvelope", "inSR": 4326,
             "spatialRel": "esriSpatialRelIntersects", "outSR": 4326, "f": "geojson", "resultOffset": start,
             "resultRecordCount": 1000, "returnGeometry": "true"}
        if offset:
            p["maxAllowableOffset"] = offset
            p["geometryPrecision"] = 5
        req = urllib.request.Request(url + "/query?" + urllib.parse.urlencode(p), headers={"User-Agent": "gray-county-watch map"})
        d = json.loads(urllib.request.urlopen(req, timeout=180).read())
        if "error" in d:
            raise RuntimeError(d["error"])
        got = d.get("features") or []
        feats += got
        if len(got) < 1000 and not d.get("properties", {}).get("exceededTransferLimit") and not d.get("exceededTransferLimit"):
            return feats
        start += len(got)


def main(names) -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    rc = 0
    for name in names or list(LAYERS) + ["whcr"]:
        url, where, fields, offset = LAYERS.get(name) or (WHCR, "corridor polygons", "", None)
        try:
            feats = whcr() if name == "whcr" else query(url, where, fields, offset)
        except Exception as e:  # one unreachable service should not stop the rest
            print(f"{name}: FAILED {e}")
            rc = 1
            continue
        for f in feats:
            f.pop("id", None)
        (OUT / f"context-{name}.geojson").write_text(json.dumps(
            {"type": "FeatureCollection", "source": url, "where": where, "features": feats}, separators=(",", ":")) + "\n",
            encoding="utf-8")
        print(f"{name}: {len(feats)} features")
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
