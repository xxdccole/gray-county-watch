"""Build the context overlays of the Kansas energy map: existing grid, aviation, wildlife.

Purpose: write data/wind-map/ks-context.js (window.KS_CONTEXT) and ks-context.geojson from the saved
data/wind-map/sources/context-*.geojson files (refresh with scripts/fetch_context_layers.py) and the OSM substation
points already used by the permit map. No network.
Usage: python scripts/context_map.py
Stamp: [R3 claude-opus-5-5 2026-12-22]

Privacy: private-use airfields are shown with their FAA identifier only; their names are often a person's or a farm's.
"""
from __future__ import annotations

import csv
import re
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "data" / "wind-map" / "sources"
LAYERS = {  # key: (label, group, default on)
    "tx345": ("Existing transmission, 345 kV", "Existing grid", True),
    "tx230": ("Existing transmission, 230 kV", "Existing grid", True),
    "tx115": ("Existing transmission, 115-161 kV", "Existing grid", False),
    "subs": ("Substations (OpenStreetMap, partial)", "Existing grid", False),
    "apt": ("Public-use airports", "Aviation", True),
    "apt_priv": ("Private-use airfields and heliports (identifier only)", "Aviation", False),
    "apt_mil": ("Military airfields", "Aviation", True),
    "mtr": ("Military training routes (center line)", "Aviation", False),
    "sua": ("Special use airspace (MOA, restricted, alert)", "Aviation", False),
    "rules_block": ("Counties that block wind or solar (moratorium or ban)", "County rules", False),
    "rules_regs": ("Counties with wind or solar rules or agreements", "County rules", False),
    "rules_none": ("Counties with no wind or solar rules found", "County rules", False),
    "rules_unk": ("Counties not yet reviewed", "County rules", False),
    "tallgrass": ("Tallgrass Prairie Heartland (state wind moratorium area)", "County rules", False),
    "lepc": ("Lesser prairie-chicken estimated occupied range (2022)", "Wildlife", False),
    "whcr": ("Whooping crane migration corridor (50, 75, 95 percent)", "Wildlife", False),
}
SOURCES = {
    "tx": "HIFLD Electric Power Transmission Lines (lines of 115 kV and up)",
    "subs": "OpenStreetMap power=substation, Kansas subset used by the permit map (ODbL)",
    "apt": "FAA Aeronautical Information Services, US_Airport",
    "mtr": "FAA Aeronautical Information Services, MTR_Segment",
    "sua": "FAA Aeronautical Information Services, Special_Use_Airspace",
    "lepc": "WAFWA Lesser Prairie-Chicken Interstate Working Group, estimated occupied range (updated 4/20/2022)",
    "ku": "University of Kansas, Kansas Energy Transition Atlas (county entries dated Oct-Nov 2024; solar layer updated Apr 2025)",
    "whcr": "USGS ScienceBase, Map of whooping crane migration corridor (Pearse et al.)",
}


def load(name):
    p = SRC / f"context-{name}.geojson"
    return json.loads(p.read_text(encoding="utf-8"))["features"] if p.exists() else []


def feat(geom, layer, label, detail="", src="", links=None):
    p = {"layer": layer, "label": label, "detail": detail, "source": src}
    if links:
        p["links"] = links
    return {"type": "Feature", "geometry": geom, "properties": p}


def dist(v, unit="m"):
    """KU atlas distances are meters or multiples of tip height (H); show feet."""
    if v in (None, ""):
        return ""
    t = str(v).strip()
    try:
        return f"{float(t) * 3.28084:,.0f} ft" if unit == "m" else f"{float(t):,.0f} ft"
    except ValueError:
        t = re.sub(r"([0-9.]+)\s*(?:meters|m)\b", lambda m: f"{float(m.group(1)) * 3.28084:,.0f} ft", t)
        return re.sub(r"([0-9.]*)H\b", lambda m: (m.group(1) or "1") + " x tip height", t).replace("  ", " ").strip()


def county_rules():
    gcw = json.loads((SRC / "county-rules-gcw.json").read_text(encoding="utf-8"))["counties"]
    solar = {f["properties"]["Name"]: f["properties"] for f in load("ku_solar")}
    out = []
    for f in sorted(load("ku_wind"), key=lambda f: f["properties"]["NAME"]):
        w, name = f["properties"], f["properties"]["NAME"]
        s = solar.get(name, {})
        wf = (w.get("Legal_or_Policy_Framework") or "").strip()
        sp, sb = (s.get("Presence_of_Regulation") or "").strip(), (s.get("EnablingorBlocking") or "").strip()
        if "oratorium" in wf or sb == "Blocking":
            layer = "rules_block"
        elif wf or sp.startswith("Yes"):
            layer = "rules_regs"
        elif not wf and sp == "No":
            layer = "rules_none"
        else:
            layer = "rules_unk"
        parts, links = [], []
        if name in gcw:
            parts.append("Gray County Watch: " + gcw[name]["note"])
            links.append({"t": "County record", "u": gcw[name]["link"]})
        wind = [wf or "no wind framework recorded"]
        for lab, key in (("height limit", "Height__M"), ("property line setback", "Property_line_Setbacks_M"), ("road setback", "Road_Setbacks_M"),
                         ("structure setback", "Structure_Setbacks_M"), ("transmission line setback", "Transmission_Line_Setback_M")):
            if dist(w.get(key)):
                wind.append(f"{lab} {dist(w.get(key))}")
        if w.get("Sound_Db"):
            wind.append(f"sound {w['Sound_Db']:g} dB")
        if w.get("Ditance_from_Settlement_in_Mile"):
            wind.append(f"{w['Ditance_from_Settlement_in_Mile']} mi from towns")
        parts.append("KU atlas, wind: " + "; ".join(wind))
        sol = [s.get("LagalandPolicyFrameworkSolar") or ("regulation: " + sp.lower() if sp else "no solar entry")]
        if sb:
            sol.append(sb.lower())
        for lab, key in (("height limit", "Maximum_height_in_feet"), ("property line setback", "Minimum_setback_from_property_l"),
                         ("road setback", "Minimum_setback_from_public_rig"), ("residence setback", "Minimum_distance_or_setback_fro")):
            if s.get(key) not in (None, ""):
                sol.append(f"{lab} {dist(s.get(key), 'ft')}")
        parts.append("KU atlas, solar: " + "; ".join(sol))
        for t, u in (("Wind rule (KU source)", w.get("Link")), ("Solar rule (KU source)", s.get("Link_to_the_Regulation"))):
            u = str(u or "").split(" & ")[0].strip()
            if u.startswith("http") and all(l["u"] != u for l in links):
                links.append({"t": t, "u": u})
        out.append(feat(f["geometry"], layer, name, " | ".join(parts), SOURCES["ku"], links))
    for f in load("tallgrass"):
        out.append(feat(f["geometry"], "tallgrass", "Tallgrass Prairie Heartland", "Area covered by the Tallgrass Heartland wind moratorium",
                        SOURCES["ku"], [{"t": "Background", "u": f["properties"]["Link"]}] if f["properties"].get("Link") else None))
    return out


def build():
    out = []
    for f in load("transmission"):
        q = f["properties"]
        v = q.get("VOLTAGE") or 0
        layer = "tx345" if v >= 300 else "tx230" if v >= 200 else "tx115"
        ends = " to ".join(s for s in (q.get("SUB_1"), q.get("SUB_2")) if s and not s.startswith(("UNKNOWN", "TAP", "NOT AVAILABLE")))
        out.append(feat(f["geometry"], layer, f"{v:g} kV line" if v > 0 else "Transmission line",
                        "; ".join(x for x in ((q.get("OWNER") or "").title(), ends, (q.get("STATUS") or "").lower()) if x), SOURCES["tx"]))
    for r in csv.DictReader(l for l in (ROOT / "data" / "permit-map" / "sources" / "sites.csv").open(encoding="utf-8") if not l.startswith("#")):
        out.append(feat({"type": "Point", "coordinates": [float(r["lon"]), float(r["lat"])]}, "subs", r["name"],
                        f"{r['kv']} kV" if r.get("kv") else "", SOURCES["subs"]))
    for f in load("airports"):
        q = f["properties"]
        if q.get("MIL_CODE") in ("MIL", "ALL") or "AFB" in (q.get("NAME") or ""):
            layer, label = "apt_mil", f"{q['NAME']} ({q['IDENT']})"
        elif q.get("PRIVATEUSE"):
            layer, label = "apt_priv", f"Private-use {'heliport' if q.get('TYPE_CODE') == 'HP' else 'airfield'} {q['IDENT']}"
        else:
            layer, label = "apt", f"{q['NAME']} ({q['IDENT']})"
        detail = (q.get("SERVCITY") or "").title() if layer != "apt_priv" else ""
        if q.get("IAPEXISTS") and layer != "apt_priv":
            detail += "; has an instrument approach"
        out.append(feat(f["geometry"], layer, label, detail.strip("; "), SOURCES["apt"]))
    for f in load("mtr"):
        q = f["properties"]
        kind = {"I": "IR (instrument)", "V": "VR (visual)", "S": "SR (slow speed)"}.get(q.get("ROUTETYPE") or "", q.get("ROUTETYPE") or "")
        alt = f"{q.get('LOWER_VAL')}-{q.get('UPPER_VAL')} {q.get('UPPER_UOM') or ''}".strip()
        width = f"; width {q.get('WIDTHLEFT')}+{q.get('WIDTHRIGHT')} nm" if q.get("WIDTHLEFT") else ""
        out.append(feat(f["geometry"], "mtr", f"Military training route {q.get('IDENT')}", f"{kind}; {alt}{width}", SOURCES["mtr"]))
    for f in load("sua"):
        q = f["properties"]
        t = {"A": "Alert area", "R": "Restricted area", "M": "Military operations area", "W": "Warning area"}.get(q.get("TYPE_CODE"), q.get("TYPE_CODE"))
        out.append(feat(f["geometry"], "sua", f"{q.get('NAME')} ({t})",
                        f"{q.get('LOWER_VAL')}-{q.get('UPPER_VAL')} {q.get('UPPER_UOM') or ''}; {q.get('TIMESOFUSE') or ''}".strip("; "), SOURCES["sua"]))
    out += county_rules()
    for f in load("lepc"):
        out.append(feat(f["geometry"], "lepc", "Lesser prairie-chicken estimated occupied range",
                        f"{f['properties'].get('ecoregion')} ecoregion", SOURCES["lepc"]))
    for f in sorted(load("whcr"), key=lambda f: -f["properties"]["corridor_pct"]):
        out.append(feat(f["geometry"], "whcr", f"Whooping crane migration corridor, {f['properties']['corridor_pct']} percent", "", SOURCES["whcr"]))
    return out


def main() -> int:
    feats = build()
    gen = json.loads((SRC / "SOURCES.json").read_text(encoding="utf-8"))["as_of"]
    doc = {"type": "FeatureCollection", "name": "gcw-ks-context-v1", "generated": gen,
           "layers": {k: {"label": v[0], "group": v[1], "on": v[2]} for k, v in LAYERS.items()}, "features": feats}
    text = json.dumps(doc, separators=(",", ":"))
    (ROOT / "data" / "wind-map" / "ks-context.geojson").write_text(text + "\n", encoding="utf-8")
    (ROOT / "data" / "wind-map" / "ks-context.js").write_text("window.KS_CONTEXT=" + text + ";\n", encoding="utf-8")
    from collections import Counter
    print(len(feats), dict(Counter(f["properties"]["layer"] for f in feats)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
