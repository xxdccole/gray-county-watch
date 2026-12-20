"""Reviewed development ledger. No reads of Facebook, user uploads or private inboxes."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal
from html import escape as e
import json
from math import isfinite
import re
from urllib.parse import urlsplit

from civic import STRIP_MARKER
from common import DATA, ROOT, asset_url, public_url, long_date
from property_tax import study_totals

PATH = "budget/projects/index.html"
LEDGER = DATA / "project-benefits.json"
TRACKS = {"public": "Public payments", "work": "Employment", "business": "Economic activity",
          "private": "Private benefits", "cost": "Public costs", "offset": "Cost recovery", "context": "Project scope"}
STAGES = ("Projected", "Approved", "Contracted", "Received", "Observed", "Unresolved", "Superseded")
IDENT = re.compile(r"[a-z][a-z0-9-]*")


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def numeric(value):
    return type(value) in (int, float) and isfinite(value) and value >= 0


def validate(data):
    reviewed = date.fromisoformat(data["reviewed"])
    refs = data["sources"]
    for key, ref in refs.items():
        url = urlsplit(ref["url"])
        check(IDENT.fullmatch(key) and url.scheme == "https" and url.hostname and not url.username
              and all(ref[k].strip() for k in ("name", "pin", "date")), f"Bad source {key}")
    ids, receipts = set(), set()
    prefixes = sorted((p["id"] for p in data["projects"]), key=len, reverse=True)
    for project in data["projects"]:
        key = project["id"]
        check(IDENT.fullmatch(key) and key not in ids, f"Duplicate or invalid project {key}")
        ids.add(key)
        check(project["counties"] and project["claims"] and all(project[k].strip() for k in
              ("name", "type", "owner", "scope", "finding", "next")), f"Incomplete project {key}")
        parents, sums = {}, defaultdict(Decimal)
        for c in project["claims"]:
            cid = c["id"]
            owner = next((pid for pid in prefixes if cid.startswith(pid + "-")), None)
            check(IDENT.fullmatch(cid) and owner == key and cid not in ids, f"Bad ID {cid}")
            check(c["unit"] in ("USD", "job-years", "jobs", "FTE", "percent", "MW")
                  and c["qualifier"] in ("", "Range", "At least", "Up to", "About"), f"Bad unit or bound on {cid}")
            check(("part_of" in c) == ("split" in c), f"Incomplete breakdown on {cid}")
            ids.add(cid)
            check(c["stage"] in STAGES and c["track"] in TRACKS and all(c[k].strip() for k in
                  ("metric", "period", "recipient", "unit", "basis")), f"Missing evidence fields on {cid}")
            check(c["sources"] and set(c["sources"]) <= refs.keys(), f"Source missing on {cid}")
            amt = c["amount"]
            check(amt is None or numeric(amt), f"Invalid amount on {cid}")
            check((c["qualifier"] == "Range") == ("high" in c), f"Missing range endpoint on {cid}")
            if "high" in c:
                check(numeric(amt) and numeric(c["high"]) and c["high"] > amt, f"Invalid range on {cid}")
            check(c["stage"] != "Unresolved" or amt is None, f"Unresolved amount must be null on {cid}")
            if c["stage"] == "Received":
                check(c["track"] in ("public", "offset") and numeric(amt) and c["unit"] == "USD"
                      and not c["qualifier"] and c.get("payer") and c.get("receipt_id")
                      and c.get("receipt_source") in c["sources"]
                      and refs[c["receipt_source"]].get("kind") == "receipt" and c.get("received")
                      and date.fromisoformat(c["received"]) <= reviewed,
                      f"Receipt needs a dated, attributable ledger source on {cid}")
                check(c["receipt_id"] not in receipts, f"Receipt counted twice on {cid}")
                receipts.add(c["receipt_id"])
            if "part_of" in c:
                parent = parents.get(c["part_of"])
                check(parent and "part_of" not in parent and parent["unit"] == c["unit"]
                      and parent["track"] == c["track"] and parent["stage"] == c["stage"]
                      and numeric(amt) and numeric(parent["amount"]) and amt <= parent["amount"]
                      and c.get("split") in ("subset", "timing", "recipient", "installments"),
                      f"Invalid breakdown on {cid}")
                sums[(parent["id"], c["split"])] += Decimal(str(amt))
            parents[cid] = c
        for (parent, split), total in sums.items():
            delta = total - Decimal(str(parents[parent]["amount"]))
            # Preserve the published $1 mismatch between SER tables.
            if split == "subset":
                check(delta <= 0, f"Subsets exceed {parent}")
            else:
                allowed = 1 if (parent, split) == ("cimarron-mix", "recipient") else 0
                check(delta == allowed, f"Recheck {parent} {split} difference of {delta}")
    for item in data["controls"]:
        check(item["id"] not in ids and numeric(item["amount"]) and item["source"] in refs,
              "Unassigned controls cannot reuse a project record")
        ids.add(item["id"])
    return data


def reconcile(data):
    """Check amount transcriptions against independent source breakdowns."""
    values = {c["id"]: c["amount"] for p in data["projects"] for c in p["claims"]}
    breakdown = {c["id"]: (c["part_of"], c["split"]) for p in data["projects"]
                 for c in p["claims"] if "part_of" in c}
    for parent, split, parts in (
        ("helium-tax", "subset", ["county"]),
        ("helium-payments", "installments", ["due0", "due1", "due2", "due3"]),
        ("cimarron-mix", "timing", ["school", "dev", "tax"]),
        ("cimarron-mix", "recipient", ["county", "usd", "rest"]),
        ("cimarron-jobs", "subset", ["direct"]),
        ("cimarron-annual", "subset", ["earn"]),
    ):
        for part in parts:
            cid = parent.split("-")[0] + "-" + part
            check(breakdown.get(cid) == (parent, split), f"Verify overlap for {cid}")
    timing, total, county, schools, other = study_totals()
    expected = {"cimarron-mix": total, "cimarron-county": county, "cimarron-usd": schools,
                "cimarron-rest": other, "cimarron-school": timing[0][2], "cimarron-dev": timing[1][2],
                "cimarron-tax": timing[2][2], "helium-payments": 5_500_000,
                "cimarron-jobs": (13 + 74 + 8) / 10, "cimarron-build": (104 + 83 + 29) / 10,
                "grain-belt-build": 887 * 3}
    for i, amount in enumerate((500_000, 3_000_000, 1_000_000, 1_000_000)):
        expected[f"helium-due{i}"] = amount
    rates = [4058, 4180, 4305, 4434, 4567, 4704, 4845, 4991, 5141, 5295]
    expected["thresher-wind-seward"] = 99 * sum(rates)
    for key, amount in expected.items():
        check(values.get(key) == amount, f"Recorded amount differs from cross-check for {key}")


def display(c):
    if c["amount"] is None:
        return "Amount open"

    def fmt(v):
        return ("$" if c["unit"] == "USD" else "") + f"{v:,}"

    val = fmt(c["amount"])
    if "high" in c:
        val += "–" + fmt(c["high"])
    elif c["qualifier"]:
        val = c["qualifier"] + " " + val
    return val + ("" if c["unit"] == "USD" else " " + c["unit"])


def link(ref):
    return (f'<a href="{e(ref["url"])}">{e(ref["name"])}</a>'
            f' · {e(ref["date"])} · {e(ref["pin"])}')


def row(c, refs, labels):
    sources = "".join(f'<li>{link(refs[s])}</li>' for s in c["sources"])
    parent = ""
    if "part_of" in c:
        split = {"recipient": "Recipient", "timing": "Timing", "installments": "Installment",
                 "subset": "Included"}[c["split"]]
        parent = f'<small class="part">{split} · part of {e(labels[c["part_of"]])}</small>'
    return f"""<div class="benefit-line" data-stage="{e(c['stage'])}" data-track="{e(c['track'])}" data-key="{e(c['id'])}">
          <div><b>{e(c["metric"])}</b>{parent}<span>{e(c["recipient"])}</span><span>{e(c["period"])}</span></div>
          <div class="benefit-value"><strong>{e(display(c))}</strong><small>{e(c["stage"])}</small></div>
          <div class="evidence"><p>{e(c["basis"])}</p>
            <details><summary>Sources ({len(c['sources'])})</summary><ul>{sources}</ul></details>
          </div>
        </div>"""


def project_panel(p, refs, url):
    labels = {c["id"]: c["metric"] for c in p["claims"]}
    sections = []
    for track, title in TRACKS.items():
        records = [row(c, refs, labels) for c in p["claims"] if c["track"] == track]
        if records:
            sections.append(f'<section class="benefit-group"><h3>{title}</h3>{"".join(records)}</section>')
    picks = [c for c in p["claims"] if c["track"] in ("public", "work") and c["amount"] is not None
             and c["stage"] != "Superseded" and not c.get("part_of")]
    primary = picks[0] if picks else p["claims"][0]
    tag = f'{display(primary)} · {primary["stage"]}' if picks else "Evidence needed"
    caption = (f'{primary["metric"]} · {primary["recipient"]} · {primary["period"]}'
               if picks else "Public payment amount unresolved")
    ident = e(p["id"])
    tax = {"cimarron": "cimarron", "thresher-solar": "thresher"}.get(ident)
    review = f' · <a href="{url("budget/property-tax/")}#{tax}">Detailed tax review</a>' if tax else ""
    return f"""<details id="{ident}" class="benefit-project" data-counties="{e('|'.join(p['counties']))}">
      <summary><span><small>{e(p["type"])} · {e(", ".join(p["counties"]))}</small>
        <strong>{e(p["name"])}</strong></span>
        <span class="benefit-feature"><b>{e(tag)}</b><small>{e(caption)}</small></span></summary>
      <div class="benefit-body">
        <p class="identity">{e(p["owner"])} · {e(p["scope"])}</p>
        <p class="finding">{e(p["finding"])}</p>
        <p class="quiet filter-note" hidden>Filters narrow the records below. The summary covers the full project.</p>
        {''.join(sections)}
        <div class="next-record"><b>Next records to check</b><p>{e(p["next"])}</p>
          <a href="#{ident}">Project link</a>{review}
          <button class="btn secondary export-project" type="button" hidden>Download project CSV</button>
        </div>
      </div>
    </details>"""
def build_projects(config, write, html_page):
    data = validate(json.loads(LEDGER.read_text(encoding="utf-8")))
    reconcile(data)

    def url(path):
        return e(public_url(path, config))

    projects, refs = data["projects"], data["sources"]
    rows = [c for p in projects for c in p["claims"]]
    counts = Counter(c["stage"] for c in rows)
    counties = sorted({co for p in projects for co in p["counties"]})
    panels = "\n".join(project_panel(p, refs, url) for p in projects)
    controls = "".join(f'<p><b>{e(item["title"])} · {e(item["period"])} · &#36;{item["amount"]:,}</b></p>'
                       f'<p>{e(item["basis"])}</p><p>{link(refs[item["source"]])}</p>' for item in data["controls"])
    payload = json.dumps(data, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    body = f"""<main class="benefits"><div class="wrap">
      <p class="kicker"><a href="{url('budget/')}">Budget tracker</a> / Kansas development</p>
      <h1>Project benefit tracker</h1>
      <p class="benefit-lead">Who stands to benefit, when would payments arrive, and what has been received?
        Open a project to check the amounts, their sources and the records still needed.</p>
      <p class="benefit-links">Reviewed {e(long_date(data['reviewed']))}
        <a href="{url('projects/')}">Project reviews and KORA requests</a>
        <a href="#method">How we check claims</a><a href="{url('budget/property-tax/')}">Property tax review</a></p>
      <div class="benefit-counts">
        <div><b>{len(projects)}</b>Projects</div><div><b>{len(rows)}</b>Records</div>
        <div><b>{len(refs)}</b>Source links</div><div><b>{counts["Received"]}</b>Matched receipts</div>
      </div>
      <p class="benefit-intro">A missing receipt leaves the amount open. See <a href="#unassigned">county receipts without a project match</a>.
        A project can span several counties. Selecting a county shows whole projects and does not assign it a share.</p>
      <form id="benefit-filters" hidden role="search">
        <div class="benefit-options">
          <label>Project or keyword<input type="search" id="lookup" placeholder="Search records"></label>
          <label>Project footprint<select id="area"><option value="">All areas</option>
            {''.join(f'<option>{e(co)}</option>' for co in counties)}</select></label>
          <label>Category<select id="track"><option value="">All categories</option>
            {''.join(f'<option value="{k}">{title}</option>' for k, title in TRACKS.items())}</select></label>
          <label>Evidence<select id="stage"><option value="">All stages</option>
            {''.join(f'<option>{st}</option>' for st in STAGES)}</select></label>
        </div>
        <div class="benefit-actions"><output id="benefit-match-count" aria-live="polite"></output>
         <button class="btn secondary" type="reset">Reset</button>
         <button class="btn" id="export-rows" type="button">Download CSV</button></div>
      </form>
      <p id="no-records" hidden>No records match these filters. An empty result does not establish a zero benefit.</p>
      <div class="benefit-list">{panels}</div>
      <section id="unassigned" class="benefit-control"><h2>Unassigned receipts</h2>{controls}
        <a href="{url('kora/')}?template=receipts#generator">Prepare a records request</a>
      </section>
      {STRIP_MARKER}
      <section id="method">
        <h2>How we check claims</h2>
        <h3>Match each claim to a project</h3>
        <p>Check the legal entity, facility, phase, geography, recipient and time period. Compare the original claim
        with filings, agreements and public accounts. A repeated claim has one underlying source.
        The highlight beside each name is one selected record. The CSV includes a parent ID for each breakdown.
        Adding parts to a headline would count the same benefit twice.</p>
        <h3>Follow the money</h3>
        <p>Projected figures are estimates. Approval records a government action. Contracted payments depend on the terms and triggers
        of an executed agreement. Received requires a dated, project-specific transaction. Observed describes a documented fact.
        Unresolved amounts stay open. Superseded estimates remain visible for comparison.</p>
        <h3>Measure the local change</h3>
        <p>For the same years and area, compare collections with continued use of the site without the project.
        Deduct added public costs after reimbursements. Check construction, maintenance and replacement separately.
        Keep peak workers, job-years and ongoing full-time equivalents separate. Count displaced employment and lost local
        value added against new activity. Sales, wages, taxes and value added can overlap.</p>
        <p>County finances and the wider community require separate comparisons. Net benefits remain open until
        those baselines and costs are documented.</p>
        <a href="{url('data/project-benefits.json')}">Download the reviewed records and sources (JSON)</a>
      </section>
    </div><script type="application/json" id="project-data">{payload}</script>
    <script src="{e(asset_url('js/project-benefits.js', config))}"></script></main>"""
    write(ROOT / PATH, html_page(config, "Project benefit tracker", body, path=PATH,
          page_css="css/project-benefits.css",
          description="Compare Kansas project forecasts, public payments, jobs and cost recovery with agreements and county records."))
    return PATH
