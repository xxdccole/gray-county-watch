"""Trace the Grain Belt Express Phase 1 HVDC line from the DOE final EIS overview map.

Purpose: the DOE final EIS for Grain Belt Express (DOE/EIS-0554, July 2025), Appendix 7, PDF page 40 ("KOP Overview
Map", 1:2,300,000, GCS North American 1983) draws the proposed HVDC line as vector linework. No public GIS of the route
was found, so this script reads that linework and converts page points to longitude and latitude.
Georeference: the map is drawn in geographic coordinates (equal-angle), so a page point maps linearly to lon/lat. Control:
the Kansas-Nebraska border (40 N) and the Kansas-Oklahoma border (37 N) give the vertical scale; the Kansas-Missouri
border (94.6179 W) and the Kansas-Nebraska border's east end at the Missouri River (95.3085 W) give the horizontal
scale. Check: the traced line's west end falls within about 0.5 km of the KCC collector route end in Ford County.
At this map scale one line width (2 pt) is about 1.5 km on the ground, so the trace is approximate (about +/- 1 km).
Writes data/permit-map/sources/gbe-hvdc-feis-trace.geojson. Not run by the monthly refresh (the source PDF is fixed).
Usage: python scripts/trace_gbe_hvdc.py <path to final-eis-0554-grain-belt-transmission-line-app-7-072025.pdf>
Needs: pdfplumber.
Stamp: [R3 claude-opus-5-5 2026-12-22]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pdfplumber

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "permit-map" / "sources" / "gbe-hvdc-feis-trace.geojson"
SRC = "https://www.energy.gov/sites/default/files/2025-07/final-eis-0554-grain-belt-transmission-line-app-7-072025.pdf"
PAGE = 39  # zero-based; printed page 40 of the PDF
KS_N_Y, KS_S_Y = 161.3, 573.3      # page y (from top) of 40 N and 37 N (Kansas north and south borders)
MO_X, NE_END_X = 801.2, 706.5      # page x of 94.6179 W (KS-MO border) and 95.3085 W (KS-NE border at the river)
KX = (MO_X - NE_END_X) / (95.3085 - 94.6179)
KY = (KS_S_Y - KS_N_Y) / 3.0
MAP_FRAME = (17, 18, 1207, 664)    # x0, top, x1, bottom of the main map; the Fort Larned inset is excluded below
INSET = (255, 452, 567, 562)


def to_ll(p):
    return [round(-94.6179 + (p[0] - MO_X) / KX, 5), round(40.0 - (p[1] - KS_N_Y) / KY, 5)]


def rdp(pts, eps):
    if len(pts) < 3:
        return pts
    (x0, y0), (x1, y1) = pts[0], pts[-1]
    dx, dy = x1 - x0, y1 - y0
    n = (dx * dx + dy * dy) ** 0.5 or 1e-12
    dmax, idx = 0.0, 0
    for i in range(1, len(pts) - 1):
        d = abs(dy * pts[i][0] - dx * pts[i][1] + x1 * y0 - y1 * x0) / n
        if d > dmax:
            dmax, idx = d, i
    if dmax <= eps:
        return [pts[0], pts[-1]]
    return rdp(pts[: idx + 1], eps)[:-1] + rdp(pts[idx:], eps)


def inside(p, box):
    return box[0] <= p[0] <= box[2] and box[1] <= p[1] <= box[3]


def main(pdf_path: str) -> int:
    page = pdfplumber.open(pdf_path).pages[PAGE]
    text = page.extract_text() or ""
    if "HVDC Line" not in text or "1:2,300,000" not in text:
        print("unexpected page content; is this Appendix 7 of the July 2025 final EIS?", file=sys.stderr)
        return 1
    lines = []
    for o in page.curves + page.lines:
        if str(o.get("stroking_color")) != "(1.0, 0.0, 0.0)" or round(o.get("linewidth") or 0, 2) != 2.0:
            continue
        pts = o["pts"]
        if len(pts) < 3 or not all(inside(p, MAP_FRAME) and not inside(p, INSET) for p in pts):
            continue  # legend swatch, inset map
        lines.append(rdp([to_ll(p) for p in pts], 0.0015))
    feats = [{"type": "Feature", "geometry": {"type": "LineString", "coordinates": c},
              "properties": {"part": i + 1, "points": len(c)}} for i, c in enumerate(lines)]
    doc = {"type": "FeatureCollection", "name": "gbe-hvdc-feis-trace",
           "source": SRC, "source_page": PAGE + 1, "source_title": "Grain Belt Express Transmission Line Final EIS, Appendix 7, KOP Overview Map",
           "method": "vector linework read from the PDF; linear georeference from state borders; about +/- 1 km",
           "features": feats}
    OUT.write_text(json.dumps(doc, separators=(",", ":")) + "\n", encoding="utf-8")
    print(len(feats), "parts", sum(len(c) for c in lines), "points")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(sys.argv[1]))
