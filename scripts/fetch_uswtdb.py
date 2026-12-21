"""Summarize Kansas wind projects and their FAA obstruction determinations from the U.S. Wind Turbine Database.

Usage: python -B scripts/fetch_uswtdb.py   (network; writes data/permit-map/sources/uswtdb-ks-projects.csv)
Source: USGS/LBNL/ACP U.S. Wind Turbine Database API (public domain), one row per turbine, which carries the
FAA aeronautical study number (ASN) for each turbine. One output row per project: turbine count, ASN count and
years, capacity, tallest tip height, counties and the mean turbine position.
[R3 claude-opus-5-5 2026-12-21]
"""
import csv
import json
import urllib.request
from collections import defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/permit-map/sources/uswtdb-ks-projects.csv"
URL = ("https://energy.usgs.gov/api/uswtdb/v1/turbines?t_state=eq.KS"
       "&select=case_id,faa_asn,p_name,p_year,p_cap,t_county,t_ttlh,xlong,ylat")


def main():
    req = urllib.request.Request(URL, headers={"User-Agent": "gray-county-watch permit map"})
    rows = json.loads(urllib.request.urlopen(req, timeout=180).read())
    groups = defaultdict(list)
    for r in rows:
        groups[(r["p_name"], r["p_year"])].append(r)
    with OUT.open("w", newline="", encoding="utf-8") as f:
        f.write(f"# Source: U.S. Wind Turbine Database API (USGS, public domain), fetched {date.today().isoformat()}. "
                "One row per project; FAA ASNs are the aeronautical study numbers the database lists for its turbines.\n")
        w = csv.writer(f)
        w.writerow(["project", "year", "turbines", "capacity_mw", "counties", "lat", "lon", "asn_count",
                    "asn_first_year", "asn_last_year", "max_tip_m"])
        for (name, year), ts in sorted(groups.items(), key=lambda kv: (str(kv[0][0]), kv[0][1] or 0)):
            asns = sorted({t["faa_asn"] for t in ts if t["faa_asn"] and t["faa_asn"] != "-9999"})
            years = sorted(a[:4] for a in asns)
            caps = {t["p_cap"] for t in ts if t["p_cap"] and t["p_cap"] > 0}
            tips = [t["t_ttlh"] for t in ts if t["t_ttlh"] and t["t_ttlh"] > 0]
            w.writerow([name, year if year and year > 0 else "", len(ts), max(caps) if caps else "",
                        "; ".join(sorted({t["t_county"].replace(" County", "") for t in ts})),
                        round(sum(t["ylat"] for t in ts) / len(ts), 5), round(sum(t["xlong"] for t in ts) / len(ts), 5),
                        len(asns), years[0] if years else "", years[-1] if years else "", max(tips) if tips else ""])
    print(len(rows), "turbines,", len(groups), "projects")


if __name__ == "__main__":
    main()
