"""Build projects/terms.html, the public page of possible contract terms, from data/contract-terms.json.

Purpose: publish the model permit and agreement terms (K01-K36) and the test requirements behind them (T01-T30) from
the December 22, 2026 consolidated review as possible terms for the county to consider, each tied to its review
criterion (CF code, the same codes as the New review worksheet). Static page, no script.
Usage: python scripts/contract_terms.py
Stamp: [R3 claude-opus-5-5 2026-12-22]
"""
from __future__ import annotations

import html
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "data" / "contract-terms.json"
OUT = ROOT / "projects" / "terms.html"
e = html.escape


def fail(msg):
    print("contract_terms: " + msg, file=sys.stderr)
    sys.exit(1)


def label(text: str) -> str:
    """Bold the EXISTING / PROPOSED / COMPARATOR / SCREEN ONLY labels the review uses."""
    return re.sub(r"\b(EXISTING(?: rule| federal rule)?|PROPOSED|COMPARATOR|SCREEN ONLY)\b", r"<b>\1</b>", e(text or ""))


def main() -> int:
    d = json.loads(SRC.read_text(encoding="utf-8"))
    cf, terms, tests = d["criteria"], d["terms"], d["tests"]
    if len(terms) != 36 or len(tests) != 30 or len(cf) != 32:
        fail("expected 36 terms, 30 tests and 32 criteria")
    for row in terms + tests:
        if row["criterion"] not in cf:
            fail("unknown criterion " + row["criterion"])
    tests_by = {}
    for t in tests:
        tests_by.setdefault(t["criterion"], []).append(t["id"])
    order = sorted({r["criterion"] for r in terms + tests}, key=lambda c: list(cf).index(c))

    def term(k):
        rel = tests_by.get(k["criterion"], [])
        return f"""<article class="card" id="{e(k['id'])}">
<p class="code">{e(k['id'])} · {e(k['instrument'])}</p><h3>{e(k['title'])}</h3>
<p>{label(k['standard'])}</p>
<dl><dt>Notice of a problem</dt><dd>{e(k['notice'])}</dd><dt>Fix</dt><dd>{e(k['remedy'])}</dd>
<dt>Time to fix</dt><dd>{e(k['time'])}</dd><dt>If not fixed</dt><dd>{label(k['penalty'])}</dd></dl>
{('<p class="small">Tests: ' + ', '.join(f'<a href="#{t}">{t}</a>' for t in rel) + '</p>') if rel else ''}</article>"""

    def test(t):
        cells = [("Measure", "metric"), ("Where", "where"), ("Method", "method"), ("Before construction", "baseline"),
                 ("At start-up", "commissioning"), ("In operation", "operation"), ("Action level", "action"), ("Who fixes, by when", "who")]
        dl = "".join(f"<dt>{a}</dt><dd>{label(t[b])}</dd>" for a, b in cells if t.get(b))
        return f"""<article class="card" id="{e(t['id'])}"><p class="code">{e(t['id'])}</p><h3>{e(t['measure'])}</h3><dl>{dl}</dl></article>"""

    sections = []
    for c in order:
        ks = [k for k in terms if k["criterion"] == c]
        ts = [t for t in tests if t["criterion"] == c]
        sections.append(f"""<section id="{e(c)}"><h2>{e(c)} · {e(cf[c]['title'])} <span class="type">{e(cf[c]['type'].lower())}</span></h2>
{''.join(term(k) for k in ks)}{('<h4>Tests</h4>' + ''.join(test(t) for t in ts)) if ts else ''}</section>""")
    toc = "".join(f'<a href="#{e(c)}">{e(c)} {e(cf[c]["title"])}</a>' for c in order)
    page = f"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src 'self'; form-action 'none'; base-uri 'none'">
<title>Possible contract terms for energy projects | Gray County Watch</title>
<meta name="description" content="Model permit and agreement terms, with the tests behind them, for the county to consider before energy project agreements are signed.">
<link rel="icon" href="../favicon.ico">
<style>
*{{box-sizing:border-box}}
:root{{--pine:#153d32;--paper:#f7f6ef;--line:#d3dcd2;--muted:#506357}}
body{{margin:0;background:var(--paper);color:#22372d;font:16px/1.55 'Segoe UI',system-ui,sans-serif}}
header{{background:var(--pine);border-bottom:3px solid #d4a850}}header a{{color:white;text-decoration:none}}
header>div,main{{width:min(1000px,calc(100% - 32px));margin:auto}}header>div{{min-height:60px;display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;font-size:15px}}
header .brand{{font:600 23px Georgia,serif}}a{{color:#175b48}}
main{{padding:24px 0 48px}}h1,h2,h3{{font-family:Georgia,serif;color:var(--pine);line-height:1.2}}h1{{font-size:clamp(30px,5vw,46px);margin:.2em 0}}
h2{{font-size:24px;margin:1.6em 0 .5em;border-top:1px solid var(--line);padding-top:.8em}}h3{{font-size:19px;margin:.1em 0 .4em}}h4{{margin:1em 0 .3em}}
.lead{{font-size:17px}}.note{{background:white;border:1px solid var(--line);border-left:4px solid #d4a850;padding:12px 16px;border-radius:6px}}
.toc{{display:flex;flex-wrap:wrap;gap:6px 14px;font-size:15px}}.card{{background:white;border:1px solid var(--line);border-radius:8px;padding:14px 16px;margin:10px 0}}
.code,.small,.type{{font-size:14px;color:var(--muted)}}.code{{margin:0;font-weight:700;letter-spacing:.5px}}.type{{font:15px 'Segoe UI',system-ui,sans-serif}}
dl{{display:grid;grid-template-columns:minmax(120px,190px) 1fr;gap:4px 14px;margin:.5em 0}}dt{{font-weight:650;color:var(--muted)}}dd{{margin:0}}
@media (max-width:600px){{dl{{grid-template-columns:1fr}}dt{{margin-top:6px}}}}
</style></head><body>
<header><div><a class="brand" href="../">Gray County Watch</a><nav><a href="./">Project reviews</a> · <a href="./#worksheet">New review</a> · <a href="wind-map.html">Kansas energy map</a></nav></div></header>
<main>
<p class="code">Reviewed {e(d['as_of'])}</p>
<h1>Possible contract terms for energy projects</h1>
<p class="lead">These are terms a county could write into a conditional use permit, a road, closure or payment agreement, or a construction authorization before it signs. Each one names the standard, how a problem is reported, the fix, the time allowed and what happens if it is not fixed. They are grouped by the review criteria used in the <a href="./#worksheet">New review</a> worksheet.</p>
<div class="note"><p><b>Drafts to consider, not adopted rules.</b> None of these is in force unless a county adopts it. Amounts and times are starting points. Counsel, a licensed engineer and an insurance broker should review the wording before any of it is used. This is not legal, engineering or insurance advice.</p>
<p><b>EXISTING</b> means the term already appears in a signed Gray County agreement or an adopted rule. <b>PROPOSED</b> is a starting value. <b>COMPARATOR</b> comes from another state, county or study and is not a Kansas limit. <b>SCREEN ONLY</b> marks a test that starts an investigation and does not by itself show a cause.</p></div>
<h2>Criteria</h2><div class="toc">{toc}</div>
{''.join(sections)}
<p class="small">Source: {e(d['source'])}. {len(terms)} terms and {len(tests)} tests.</p>
</main></body></html>
"""
    OUT.write_text(page, encoding="utf-8")
    print(f"terms.html: {len(terms)} terms, {len(tests)} tests, {len(order)} criteria")
    return 0


if __name__ == "__main__":
    sys.exit(main())
