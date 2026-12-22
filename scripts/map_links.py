"""Link energy-map projects to their Gray County Watch reviews and records requests.

Purpose: write data/wind-map/ks-reviews.js (window.KS_REVIEWS) keyed by the map's normalised project name, with the
review link, open records requests, what has been sent and what is claimed. Reads data/project-records.json.
Usage: python scripts/map_links.py
Stamp: [R3 claude-opus-5-5 2026-12-22]
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALIASES = {"P": ["Pixley Solar Energy"], "W": ["Triton Wind"], "I": ["Iron Star"]}  # map names for review projects


def key(name: str) -> str:
    """Same rule as key() in js/wind-map.js."""
    s = re.sub(r"\b(llc|l\.l\.c|inc|farm|project|energy center|co)\b", " ", str(name).lower())
    s = re.sub(r"[^a-z0-9]+", " ", s).strip()
    s = re.sub(r"\s+wind$", "", s)
    return re.sub(r"\s+", "-", s)


def main() -> int:
    d = json.loads((ROOT / "data" / "project-records.json").read_text(encoding="utf-8"))
    offices = {o["id"]: o["name"] for o in d["offices"]}
    sent = {}
    for lg in d["log"]:
        if lg.get("status") != "Draft":
            for r in lg.get("records") or []:
                sent[r] = lg.get("date")
    as_of = json.loads((ROOT / "data" / "wind-map" / "sources" / "SOURCES.json").read_text(encoding="utf-8"))["as_of"]
    claimed = {}
    for c in d.get("claims") or []:
        if c.get("status") == "claimed" and (c.get("expires") or "") >= as_of:
            for r in c.get("records") or []:
                claimed[r] = c.get("expires")
    out = {}
    for p in d["projects"]:
        recs = [{"id": r["id"], "title": r["title"], "office": offices.get(r["custodian"], r["custodian"]),
                 "sent": sent.get(r["id"]), "claimed": claimed.get(r["id"])}
                for r in d["records"] if r["project"] == p["name"]]
        logs = [{"date": lg["date"], "title": lg["title"], "status": lg["status"], "office": offices.get(lg["office"], lg["office"])}
                for lg in d["log"] if lg["project"] == p["id"] and lg.get("status") != "Draft"]
        entry = {"id": p["id"], "name": p["name"], "kind": p.get("kind"), "summary": p.get("summary"),
                 "review": "./#project/" + p["id"], "records": recs, "log": logs}
        for name in [p["name"]] + ALIASES.get(p["id"], []):
            out[key(name)] = entry
    text = json.dumps(out, separators=(",", ":"), ensure_ascii=False)
    (ROOT / "data" / "wind-map" / "ks-reviews.js").write_text("window.KS_REVIEWS=" + text + ";\n", encoding="utf-8")
    print(len(d["projects"]), "reviews,", len(out), "map keys")
    return 0


if __name__ == "__main__":
    sys.exit(main())
