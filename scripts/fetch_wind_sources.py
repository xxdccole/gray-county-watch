"""Fetch the public sources for the Kansas wind and solar map.

Purpose: download (1) every Kansas turbine in the U.S. Wind Turbine Database (USGS) and (2) the FAA wind
turbine study file that the U.S. Fish and Wildlife Service republishes monthly, (3) the USGS Large-Scale Solar
Photovoltaic Database (USPVDB) polygons, and save trimmed Kansas
copies in data/wind-map/sources/. scripts/wind_map.py builds the map from these files without network.
Also refreshes the SPP active interconnection queue (Kansas rows) in data/permit-map/sources/spp-gi-active-ks.csv,
finds the newest FAA monthly file when --faa-url is "auto", and writes data/wind-map/changes.md listing FAA studies
added or dropped since the previous file (new sponsors and unnamed clusters are how a new project shows up early).
Usage: python scripts/fetch_wind_sources.py [--faa-url URL|auto]
Stamp: [R3 claude-opus-5-5 2026-12-22]
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "wind-map" / "sources"
USWTDB = "https://energy.usgs.gov/api/uswtdb/v1/turbines?t_state=eq.KS"
USPVDB = "https://energy.usgs.gov/uspvdb/assets/data/uspvdbGeoJSON.zip"
FAA = "https://www.fws.gov/sites/default/files/documents/2026-12/faa_wind_turbine_update_excel_202611.zip"
USWTDB_COLS = ["case_id", "faa_asn", "p_name", "p_year", "p_tnum", "p_cap", "t_county", "t_manu", "t_model",
               "t_cap", "t_hh", "t_rd", "t_ttlh", "t_retrofit", "t_retro_yr", "xlong", "ylat"]
FAA_COLS = ["ASN", "PASN", "STATUS", "DETERMINATION", "EntDate", "CompDate", "ExpDate", "DtBuilt", "LAT_DD", "LON_DD",
            "StrCnty", "StrType", "AglProposed", "AglDet", "SponsorName", "RepName", "NrAirprt", "MLtype"]


def get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "gray-county-watch wind map"})
    return urllib.request.urlopen(req, timeout=300).read()


SPP = "https://opsportal.spp.org/Studies/GenerateActiveCSV"
SPP_OUT = ROOT / "data" / "permit-map" / "sources" / "spp-gi-active-ks.csv"


def find_faa(today=None) -> str:
    """Newest FWS-hosted FAA file: documents/<posted YYYY-MM>/faa_wind_turbine_update_excel_<data YYYYMM>.zip."""
    import datetime as dt
    t = today or dt.date.today()
    for back in range(0, 6):
        y, m = divmod(t.year * 12 + t.month - 1 - back, 12)
        data = f"{y}{m + 1:02d}"
        for post_back in (0, -1):
            py, pm = divmod(y * 12 + m + 1 - post_back, 12)
            url = f"https://www.fws.gov/sites/default/files/documents/{py}-{pm + 1:02d}/faa_wind_turbine_update_excel_{data}.zip"
            try:
                req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "gray-county-watch wind map"})
                if urllib.request.urlopen(req, timeout=60).status == 200:
                    return url
            except Exception:
                continue
    raise SystemExit("no FAA file found in the last six months; pass --faa-url")


def fetch_spp() -> int:
    raw = get(SPP).decode("utf-8-sig").splitlines()
    updated = next(csv.reader([raw[0]]))[1]
    rows = list(csv.reader(raw[1:]))
    head = [h.strip() for h in rows[0]]
    ks = [r for r in rows[1:] if len(r) > 5 and r[5].strip() == "KS"]
    buf = io.StringIO()
    buf.write(f"# Source: {SPP} (SPP GI Active queue export). Last Updated On,{updated}, Kansas rows only.\n")
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(head)
    w.writerows(ks)
    SPP_OUT.write_text(buf.getvalue(), encoding="utf-8")
    return len(ks)


def change_report(old_rows, new_rows) -> str:
    old = {r["ASN"]: r for r in old_rows}
    new = {r["ASN"]: r for r in new_rows}
    added = [new[a] for a in sorted(set(new) - set(old))]
    dropped = [old[a] for a in sorted(set(old) - set(new))]
    from collections import Counter

    def tally(rows):
        c = Counter((r["SponsorName"].strip() or "(sponsor withheld)", r["StrCnty"]) for r in rows)
        return "\n".join(f"| {s} | {c_} | {n} |" for (s, c_), n in c.most_common(40)) or "| none | | |"
    return ("# FAA wind study changes\n\n"
            f"Added: {len(added)}. Dropped (terminated, withdrawn, built and closed, or superseded): {len(dropped)}.\n\n"
            "## Added\n\n| Sponsor | County | Studies |\n|---|---|---|\n" + tally(added) +
            "\n\n## Dropped\n\n| Sponsor | County | Studies |\n|---|---|---|\n" + tally(dropped) + "\n")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--faa-url", default=FAA)
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if a.faa_url == "auto":
        a.faa_url = find_faa()
    old_faa = list(csv.DictReader((OUT / "faa-ks-wind.csv").open(encoding="utf-8"))) if (OUT / "faa-ks-wind.csv").exists() else []
    rows = json.loads(get(USWTDB))
    with (OUT / "uswtdb-ks-turbines.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, USWTDB_COLS, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        w.writerows(sorted(rows, key=lambda r: r["case_id"]))
    import openpyxl  # only needed for the FAA workbook
    z = zipfile.ZipFile(io.BytesIO(get(a.faa_url)))
    name = next(n for n in z.namelist() if n.lower().endswith(".xlsx"))
    ws = openpyxl.load_workbook(io.BytesIO(z.read(name)), read_only=True).active
    it = ws.iter_rows(values_only=True)
    head = [str(h) for h in next(it)]
    idx = {c: head.index(c) for c in FAA_COLS}
    keep = []
    for r in it:
        if str(r[head.index("StrST")] or "").upper() != "KS":
            continue
        keep.append({c: ("" if r[i] is None else (r[i].date().isoformat() if hasattr(r[i], "date") else str(r[i])))
                     for c, i in idx.items()})
    with (OUT / "faa-ks-wind.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, FAA_COLS, lineterminator="\n")
        w.writeheader()
        w.writerows(sorted(keep, key=lambda r: r["ASN"]))
    zp = zipfile.ZipFile(io.BytesIO(get(USPVDB)))
    gname = next(n for n in zp.namelist() if n.lower().endswith(".geojson"))
    g = json.loads(zp.read(gname))

    def rnd(c):
        return [round(c[0], 6), round(c[1], 6)] if isinstance(c[0], (int, float)) else [rnd(x) for x in c]
    keep_pv = ["case_id", "eia_id", "p_county", "p_name", "p_year", "p_cap_ac", "p_cap_dc", "p_tech_pri", "p_battery",
               "p_axis", "p_type", "p_agrivolt", "p_img_date", "xlong", "ylat"]
    feats = [{"type": "Feature", "properties": {k: f["properties"].get(k) for k in keep_pv},
              "geometry": {"type": f["geometry"]["type"], "coordinates": rnd(f["geometry"]["coordinates"])}}
             for f in g["features"] if f["properties"].get("p_state") == "KS"]
    feats.sort(key=lambda f: f["properties"]["case_id"])
    (OUT / "uspvdb-ks.geojson").write_text(json.dumps({"type": "FeatureCollection", "source": USPVDB, "file": gname,
                                                       "features": feats}, separators=(",", ":")) + "\n",
                                           encoding="utf-8")
    (OUT / "SOURCES.json").write_text(json.dumps({"uswtdb": USWTDB, "faa": a.faa_url, "faa_file": name, "uspvdb": USPVDB, "uspvdb_file": gname,
                                                  "as_of": __import__("datetime").date.today().isoformat()},
                                                 indent=2) + "\n", encoding="utf-8")
    report = change_report(old_faa, keep) if old_faa else "# FAA wind study changes\n\nFirst download.\n"
    (ROOT / "data" / "wind-map" / "changes.md").write_text(report, encoding="utf-8")
    n_spp = fetch_spp()
    print(f"uswtdb {len(rows)} turbines; faa {len(keep)} Kansas studies from {name}; spp {n_spp} Kansas requests")
    return 0


if __name__ == "__main__":
    sys.exit(main())
