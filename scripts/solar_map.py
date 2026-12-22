"""Build the solar and storage layer of the Kansas energy map.

Purpose: write data/wind-map/ks-solar.geojson (open data) and data/wind-map/ks-solar.js (loaded by
projects/wind-map.html) from saved public sources. No network.
Usage: python scripts/solar_map.py
Stamp: [R3 claude-opus-5-5 2026-12-22]

Sources and rules
- Operating arrays: USGS Large-Scale Solar Photovoltaic Database (USPVDB) outlines (data/wind-map/sources).
- EIA-860M solar and battery plants (data/permit-map/sources/eia860m-ks.csv): a point at the EIA plant location when
  the plant is not already a USPVDB outline (matched by EIA plant ID). Canceled or postponed plants are left off.
- County permit records: Thresher Solar CUP land, equipment and transmission corridor, and Boot Hill Energy Storage
  permit area, from data/permit-map/routes.geojson (built by scripts/permit_map.py).
- SPP interconnection requests for solar and storage (data/permit-map/permits.geojson): drawn at the grid connection
  point (substation or line), which is not the project site. Off by default on the page.
"""
from __future__ import annotations

import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WM = ROOT / "data" / "wind-map"
PM = ROOT / "data" / "permit-map"
STATUS = {
    "op": "Operating",
    "uc": "Under construction or approved (EIA)",
    "lp": "County permit record (proposed or approved)",
    "iq": "Grid interconnection request (shown at the connection point, not the site)",
}
LOCAL = {"T.SITE": "Thresher Solar", "T.TIE": "Thresher Solar", "T.COL": "Thresher Solar",
         "O.SITE": "Boot Hill Energy Storage"}


def eia_rows():
    lines = [l for l in (PM / "sources" / "eia860m-ks.csv").open(encoding="utf-8") if not l.startswith("#")]
    return [r for r in csv.DictReader(lines) if r["Technology"] in ("Solar Photovoltaic", "Batteries")]


def build() -> dict:
    feats, projects = [], {}

    def proj(pid, name, source, **kw):
        p = projects.setdefault(pid, {"id": pid, "name": name, "source": source, "status": kw.get("status"),
                                      "mw": 0.0, "tech": set(), "counties": set(), "year": kw.get("year"), "n": 0})
        return p

    def add(pid, geom, props):
        feats.append({"type": "Feature", "geometry": geom, "properties": dict(props, project_id=pid)})
        projects[pid]["n"] += 1

    pv = json.loads((WM / "sources" / "uspvdb-ks.geojson").read_text(encoding="utf-8"))
    pv_eia = set()
    for f in pv["features"]:
        q = f["properties"]
        pid = "pv-" + str(q["case_id"])
        p = proj(pid, q["p_name"] or "Unnamed array", "USPVDB", status="op", year=q["p_year"])
        p["mw"] += q["p_cap_ac"] or 0
        p["tech"].add("Solar" + (" + battery" if q.get("p_battery") else ""))
        p["counties"].add(q["p_county"])
        if q["eia_id"]:
            pv_eia.add(str(q["eia_id"]))
        add(pid, f["geometry"], {"kind": "Array outline", "status": "op", "detail": " ".join(
            str(v) for v in (q["p_axis"] and q["p_axis"].replace("_", " "), q["p_type"]) if v)})
    plants = defaultdict(list)
    for r in eia_rows():
        if r["sheet"].startswith("Canceled"):
            continue
        plants[r["Plant ID"]].append(r)
    for pid_eia, rows in sorted(plants.items()):
        st = "op" if all(r["sheet"] == "Operating" for r in rows) else "uc"
        mw = sum(float(r["Nameplate Capacity (MW)"] or 0) for r in rows)
        if pid_eia in pv_eia:  # the USPVDB outline already shows this plant
            continue
        r0 = rows[0]
        pid = "eia-" + pid_eia
        p = proj(pid, r0["Plant Name"], "EIA-860M", status=st,
                 year=r0["Operating Year"] or r0["Planned Operation Year"] or None)
        p["mw"] += mw
        p["tech"].update("Battery" if r["Technology"] == "Batteries" else "Solar" for r in rows)
        p["counties"].add(r0["County"])
        add(pid, {"type": "Point", "coordinates": [round(float(r0["Longitude"]), 5), round(float(r0["Latitude"]), 5)]},
            {"kind": "Plant location (EIA)", "status": st, "detail": f"{mw:g} MW " + ", ".join(sorted(
                {r['Technology'] for r in rows})) + ("; " + r0["Status"] if st != "op" else "")})
    routes = json.loads((PM / "routes.geojson").read_text(encoding="utf-8"))
    for f in routes["features"]:
        q = f["properties"]
        name = LOCAL.get(q.get("segment_id"))
        if not name:
            continue
        same = [k for k, v in projects.items() if v["name"] == name]
        pid = same[0] if same else "local-" + name.lower().replace(" ", "-")
        p = proj(pid, name, "County permit records", status="lp")
        p["tech"].add("Battery" if "Storage" in name else "Solar")
        p["counties"].add("Ford" if "Boot Hill" in name else "Gray")
        add(pid, f["geometry"], {"kind": q.get("layer") or q.get("kind"), "status": "lp",
                                 "detail": q.get("name"), "basis": (q.get("source") or "")[:160]})
    permits = json.loads((PM / "permits.geojson").read_text(encoding="utf-8"))
    for f in permits["features"]:
        q = f["properties"]
        tech = (q.get("technology") or "") + " " + (q.get("title") or "")
        if not q["id"].startswith("spp-") or not any(w in tech for w in ("Solar", "Battery", "Storage")):
            continue
        if q.get("location_precision") not in ("substation", "line_endpoint") or not f.get("geometry"):
            continue
        pid = q["id"]
        p = proj(pid, q["title"].split(":")[0] + " (" + ("storage" if "Battery" in tech or "Storage" in tech
                                                         else "solar") + ")", "SPP queue", status="iq")
        p["mw"] += float(q.get("capacity_mw") or 0)
        p["tech"].add("Battery" if "Battery" in tech or "Storage" in tech else "Solar")
        p["counties"].update(q.get("counties") or [])
        add(pid, f["geometry"], {"kind": "Grid connection point", "status": "iq", "detail": q["title"],
                                 "basis": q.get("location_label") or q.get("location_precision")})
    plist = []
    for p in projects.values():
        plist.append({"id": p["id"], "name": p["name"], "source": p["source"], "status": p["status"],
                      "mw": round(p["mw"], 1) or None, "tech": sorted(p["tech"]), "counties": sorted(c for c in p["counties"] if c),
                      "year": p["year"], "n": p["n"]})
    plist.sort(key=lambda p: (p["name"].lower(), p["id"]))
    return {"projects": plist, "features": feats}


def main() -> int:
    d = build()
    meta = json.loads((WM / "sources" / "SOURCES.json").read_text(encoding="utf-8"))
    out = {"type": "FeatureCollection", "name": "gcw-ks-solar-v1", "generated": meta["as_of"], "status": STATUS,
           "sources": {"uspvdb": meta.get("uspvdb"), "eia860m": "data/permit-map/sources/eia860m-ks.csv",
                       "county": "data/permit-map/routes.geojson", "spp": "data/permit-map/permits.geojson"},
           "projects": d["projects"], "features": d["features"]}
    text = json.dumps(out, separators=(",", ":"))
    (WM / "ks-solar.geojson").write_text(text + "\n", encoding="utf-8")
    (WM / "ks-solar.js").write_text("window.KS_SOLAR=" + text + ";\n", encoding="utf-8")
    from collections import Counter
    print(f"{len(d['projects'])} solar/storage groups, {len(d['features'])} features",
          dict(Counter(p['status'] for p in d['projects'])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
