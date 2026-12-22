"""Build the Kansas wind map data from the saved public sources.

Purpose: group every Kansas wind turbine, met tower and FAA-studied structure with coordinates into projects and
write data/wind-map/ks-wind.geojson (open data) and data/wind-map/ks-wind.js (what projects/wind-map.html loads).
Sources: data/wind-map/sources/ (refresh with scripts/fetch_wind_sources.py). No network.
Usage: python scripts/wind_map.py [--today YYYY-MM-DD]
Stamp: [R3 claude-opus-5-5 2026-12-22]

Rules
- Built turbines come from the U.S. Wind Turbine Database (USWTDB), grouped by its project name.
- FAA studies whose study number (ASN) is in USWTDB are the same turbine and are not repeated.
- A study is dropped when a later study names it as its prior study (PASN), so only the current one shows.
- An FAA structure the FAA records as built, within 150 m of a USWTDB turbine, is that turbine and is dropped.
- An FAA study within 2 km of a USWTDB project joins that project; otherwise it forms a project named for its sponsor.
  Joining by distance is an inference and is flagged on each point (match "near").
- Studies with no sponsor name (the FAA withholds it while studying) are clustered: points within 3 km chain into one
  group, named "Unnamed FAA filing" with its main county.
- Sponsor groups of 5 or fewer structures whose sponsor is not a business (no LLC, Inc, Corp, Company, Energy, Wind,
  Power or LP in the name; often a farm or a person) are shown as "Small turbines, <County> County";
  the sponsor name is left off the map.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "data" / "wind-map" / "sources"
OUT = ROOT / "data" / "wind-map"
PENDING = {"Pending", "Studying", "Evaluating", "Reevaluating", "Revision", "Reminder", "Public Comment", "Final"}
STATUS = {  # code: label shown on the map
    "op": "Operating (USGS turbine database)",
    "bf": "Built per FAA, not yet in the USGS database",
    "ap": "FAA no-hazard determination, not built, unexpired",
    "ex": "FAA determination expired, not recorded as built",
    "pr": "Proposed: FAA study under way",
}
KIND = {"t": "Turbine", "m": "Met tower", "a": "Aircraft detection lighting"}
GENERIC = re.compile(r"\b(llc|l\.l\.c|inc|co|company|corp|lp|project|energy|wind farm|wind project|wind energy|"
                     r"renewable energy company|renewables|north america|na)\b\.?", re.I)


BUSINESS = re.compile(r"\b(llc|l\.l\.c|inc|corp|corporation|company|energy|wind|power|lp|l\.p)\b", re.I)


def dist_m(a, b):
    la = math.radians((a[1] + b[1]) / 2)
    return math.hypot((a[0] - b[0]) * 111320 * math.cos(la), (a[1] - b[1]) * 110540)


class Grid:
    def __init__(self, pts, cell=0.03):
        self.cell, self.g = cell, defaultdict(list)
        for p in pts:
            self.g[(int(p[0] // cell), int(p[1] // cell))].append(p)

    def nearest(self, xy, reach=1):
        best, bd = None, float("inf")
        cx, cy = int(xy[0] // self.cell), int(xy[1] // self.cell)
        for i in range(cx - reach, cx + reach + 1):
            for j in range(cy - reach, cy + reach + 1):
                for p in self.g.get((i, j), ()):
                    d = dist_m(xy, p)
                    if d < bd:
                        best, bd = p, d
        return best, bd


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:48]


def sponsor_name(s):
    s = re.sub(r"\s+", " ", (s or "").replace(",", " ")).strip()
    core = re.sub(r"\s+", " ", GENERIC.sub("", s)).strip(" -.")
    out = (core or s).title() + " Wind" if core and "wind" not in core.lower() else (core or s or "Unknown").title()
    return re.sub(r"\b(Ii|Iii|Iv|Ks|Na|N\.A|Edp|Gdf|Bti|Icg|Neon)\b", lambda m: m.group(0).upper(), out)


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def build(today: date) -> dict:
    us = list(csv.DictReader((SRC / "uswtdb-ks-turbines.csv").open(encoding="utf-8")))
    faa = list(csv.DictReader((SRC / "faa-ks-wind.csv").open(encoding="utf-8")))
    projects, points = {}, []

    def proj(pid, **kw):
        if pid not in projects:
            projects[pid] = {"id": pid, "name": kw["name"], "source": kw["source"], "counties": Counter(),
                             "status": Counter(), "kinds": Counter(), "sponsors": Counter(), "year": kw.get("year"),
                             "mw": kw.get("mw"), "tnum": kw.get("tnum")}
        return projects[pid]

    built_pts = []
    for r in us:
        x, y = num(r["xlong"]), num(r["ylat"])
        if x is None or y is None:
            continue
        name = (r["p_name"] or "Unnamed USGS project").strip()
        pid = "us-" + slug(name)
        p = proj(pid, name=name, source="USWTDB", year=r["p_year"] or None, mw=num(r["p_cap"]), tnum=r["p_tnum"] or None)
        p["counties"][r["t_county"].replace(" County", "")] += 1
        p["status"]["op"] += 1
        p["kinds"]["t"] += 1
        pt = {"x": x, "y": y, "pid": pid, "k": "t", "s": "op", "asn": r["faa_asn"] or "", "h": round(num(r["t_ttlh"]) * 3.28084) if num(r["t_ttlh"]) else None,
              "info": " ".join(v for v in (r["t_manu"], r["t_model"]) if v), "m": "id",
              "yr": int(r["p_year"]) if (r["p_year"] or "").isdigit() else 0}
        points.append(pt)
        built_pts.append((x, y, pid))
    grid = Grid(built_pts)
    in_us = {r["faa_asn"] for r in us if r["faa_asn"]}
    prior = {r["PASN"] for r in faa if r["PASN"]}
    skipped = Counter()
    unnamed = []
    for r in faa:
        x, y = num(r["LON_DD"]), num(r["LAT_DD"])
        if r["ASN"] in in_us:
            skipped["same ASN as a USGS turbine"] += 1
            continue
        if r["ASN"] in prior:
            skipped["superseded by a later study"] += 1
            continue
        if x is None or y is None:
            skipped["no coordinates"] += 1
            continue
        st = r["StrType"].upper()
        kind = "m" if "MET" in st else "a" if "ADLS" in st else "t"
        if r["DtBuilt"]:
            s = "bf"
        elif r["STATUS"] in PENDING and not (r["STATUS"] == "Reminder" and r["DETERMINATION"] and r["CompDate"]):
            s = "pr"  # a Reminder with a completed determination is decided, not pending
        elif r["ExpDate"] and r["ExpDate"][:10] < today.isoformat():
            s = "ex"
        else:
            s = "ap"
        near, d = grid.nearest((x, y))
        if s == "bf" and kind == "t" and near and d <= 150:
            skipped["built per FAA, within 150 m of a USGS turbine"] += 1
            continue
        if near and d <= 2000:
            pid, match = near[2], "near"
        elif not r["SponsorName"].strip():
            unnamed.append((x, y, r, kind, s))
            continue
        else:
            name = sponsor_name(r["SponsorName"])
            pid, match = "faa-" + slug(name), "sponsor"
            proj(pid, name=name, source="FAA")
        p = projects[pid]
        p["counties"][r["StrCnty"]] += 1
        p["status"][s] += 1
        p["kinds"][kind] += 1
        p["sponsors"][r["SponsorName"].strip()] += 1
        points.append({"x": x, "y": y, "pid": pid, "k": kind, "s": s, "asn": r["ASN"],
                       "h": num(r["AglDet"]) or num(r["AglProposed"]), "info": r["SponsorName"].strip(), "m": match,
                       "st": r["STATUS"], "exp": r["ExpDate"][:10], "built": r["DtBuilt"][:10],
                       "yr": int((r["DtBuilt"] or r["EntDate"] or "0")[:4] or 0)})
    # cluster unnamed studies (single linkage, 3 km)
    parent = list(range(len(unnamed)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    ug = defaultdict(list)
    for i, u in enumerate(unnamed):
        ug[(int(u[0] // 0.05), int(u[1] // 0.05))].append(i)
    for i, u in enumerate(unnamed):
        cx, cy = int(u[0] // 0.05), int(u[1] // 0.05)
        for a in range(cx - 1, cx + 2):
            for b in range(cy - 1, cy + 2):
                for j in ug.get((a, b), ()):
                    if j > i and dist_m(u, unnamed[j]) <= 3000:
                        parent[find(j)] = find(i)
    groups = defaultdict(list)
    for i in range(len(unnamed)):
        groups[find(i)].append(unnamed[i])
    for g in sorted(groups.values(), key=lambda g: min(q[2]["ASN"] for q in g)):
        county = Counter(q[2]["StrCnty"] for q in g).most_common(1)[0][0]
        first = min(q[2]["ASN"] for q in g)
        pid = "faa-unnamed-" + slug(first)
        proj(pid, name=f"Unnamed FAA filing, {county} County ({len(g)})", source="FAA")
        for x, y, r, kind, s in g:
            p = projects[pid]
            p["counties"][r["StrCnty"]] += 1
            p["status"][s] += 1
            p["kinds"][kind] += 1
            points.append({"x": x, "y": y, "pid": pid, "k": kind, "s": s, "asn": r["ASN"],
                           "h": num(r["AglDet"]) or num(r["AglProposed"]), "info": "", "m": "cluster",
                           "yr": int((r["DtBuilt"] or r["EntDate"] or "0")[:4] or 0)})
    # small sponsor groups: show by county, no sponsor name
    for pid, p in list(projects.items()):
        biz = any(BUSINESS.search(n) for n in p["sponsors"])
        if p["source"] == "FAA" and not pid.startswith("faa-unnamed-") and sum(p["kinds"].values()) <= 5 and not biz:
            county = p["counties"].most_common(1)[0][0]
            new = "faa-small-" + slug(county)
            proj(new, name=f"Small turbines, {county} County", source="FAA")
            q = projects[new]
            for c in ("counties", "status", "kinds"):
                q[c].update(p[c])
            for pt in points:
                if pt["pid"] == pid:
                    pt["pid"], pt["info"], pt["m"] = new, "", "small"
            del projects[pid]
    plist = []
    for p in projects.values():
        n = sum(p["kinds"].values())
        xs = [q["x"] for q in points if q["pid"] == p["id"]]
        ys = [q["y"] for q in points if q["pid"] == p["id"]]
        plist.append({"id": p["id"], "name": p["name"], "source": p["source"], "n": n,
                      "status": p["status"].most_common(1)[0][0], "status_counts": dict(p["status"]),
                      "kinds": dict(p["kinds"]), "counties": [c for c, _ in p["counties"].most_common()],
                      "sponsors": [s for s, _ in p["sponsors"].most_common(3)], "year": p["year"], "mw": p["mw"],
                      "bbox": [round(min(xs), 5), round(min(ys), 5), round(max(xs), 5), round(max(ys), 5)]})
    plist.sort(key=lambda p: (p["name"].lower(), p["id"]))
    return {"projects": plist, "points": points, "skipped": dict(skipped)}


def write(d: dict, today: date) -> None:
    meta = json.loads((SRC / "SOURCES.json").read_text(encoding="utf-8"))
    idx = {p["id"]: i for i, p in enumerate(d["projects"])}
    feats = [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [round(q["x"], 5), round(q["y"], 5)]},
              "properties": {"project": d["projects"][idx[q["pid"]]]["name"], "project_id": q["pid"],
                             "kind": KIND[q["k"]], "status": STATUS[q["s"]], "faa_asn": q["asn"] or None,
                             "height_ft": q["h"], "detail": q["info"] or None, "year": q.get("yr") or None,
                             "grouping": {"id": "same project record", "near": "within 2 km of this project",
                                          "sponsor": "grouped by FAA sponsor",
                                          "cluster": "unnamed FAA studies within 3 km of each other",
                                          "small": "small sponsor, grouped by county"}[q["m"]]}} for q in d["points"]]
    gj = {"type": "FeatureCollection", "name": "gcw-ks-wind-v1", "generated": today.isoformat(), "sources": meta,
          "skipped": d["skipped"], "projects": d["projects"], "features": feats}
    (OUT / "ks-wind.geojson").write_text(json.dumps(gj, separators=(",", ":")) + "\n", encoding="utf-8")
    compact = {"generated": today.isoformat(), "sources": meta, "status": STATUS, "kind": KIND,
               "skipped": d["skipped"], "projects": d["projects"],
               "pts": [[round(q["x"], 5), round(q["y"], 5), idx[q["pid"]], q["k"], q["s"], q["asn"],
                        int(q["h"]) if q["h"] else 0, q["info"], q["m"], q.get("yr") or 0] for q in d["points"]]}
    (OUT / "ks-wind.js").write_text("window.KS_WIND=" + json.dumps(compact, separators=(",", ":")) + ";\n",
                                    encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--today", default=None)
    a = ap.parse_args()
    today = date.fromisoformat(a.today) if a.today else date.fromisoformat(
        json.loads((SRC / "SOURCES.json").read_text(encoding="utf-8")).get("as_of", date.today().isoformat()))
    d = build(today)
    write(d, today)
    c = Counter(q["s"] for q in d["points"])
    print(f"{len(d['projects'])} projects, {len(d['points'])} points {dict(c)}; skipped {d['skipped']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
