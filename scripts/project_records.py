"""Publish the curated public project register. Local worksheets are never inputs."""
import json
import re
from datetime import date
from html import escape as e
from urllib.parse import urlsplit

from common import ROOT, asset_version, public_url

PATH = "projects/index.html"
STAGES = {"R": "Records", "V": "Technical check", "M": "Milestone"}
REVIEWS = {"resolved": "Resolved", "partial": "Partly answered",
           "open": "Open", "later": "Revisit later", "unassessed": "Not yet assessed"}
# Every finding says what kind of evidence it rests on, when it was true and how it gets answered.
EVIDENCE = {"documented": "Documented in a record", "calculation": "Calculation from records",
            "inference": "Inference", "proposed": "Proposed terms, not signed", "unresolved": "Unresolved"}
CLAIMS = {"claimed": "Claimed", "sent": "Sent", "withdrawn": "Withdrawn"}
PATHS = {"kora": "Kansas Open Records Act request", "public": "Already public, no request needed",
         "non_kora": "Body outside KORA (for example SPP)", "foia": "Federal FOIA request",
         "technical": "Technical check", "milestone": "Wait for a milestone", "none": "Nothing further"}
ASSETS = ["page.css", "worksheet.css", "letters.js", "worksheet.js", "page.js"]


def verify(d):
    def check(ok, message):
        if not ok:
            raise ValueError("Project records • " + message)

    def valid(url):
        parsed = urlsplit(url)
        domain = parsed.hostname or ""
        check(parsed.scheme == "https" and domain and not parsed.username
              and not any(h in domain for h in ["dropbox", "mail.google", "drive.google", "chatgpt", "localhost"]), url)

    reviewed = date.fromisoformat(d["reviewed"])
    check(isinstance(d.get("claims"), list), "claims must be a list")
    for k in ("projects", "issues", "offices", "records", "log"):
        check(len({r["id"] for r in d[k]}) == len(d[k]) > 0, "Missing or duplicate " + k)
        for row in d[k]:
            check(re.fullmatch("[A-Za-z0-9-]+", row["id"]), "Invalid identifier")
    projects = {r["id"]: r for r in d["projects"]}
    offices = {r["id"] for r in d["offices"]}
    issues = {r["id"] for r in d["issues"]}
    covered = set()
    for r in d["offices"]:
        valid(r["url"])
        if r.get("form"):
            valid(r["form"])
        if "email" in r:
            check(re.fullmatch(r"[\w.+-]+@[\w.-]+", r["email"]), "Check office address")
    for r in d["issues"]:
        p, topic = r["id"].split("-")
        check(p in projects and topic in d["topics"] and r["stage"] in STAGES, r["id"])
        check(r.get("review") in REVIEWS, r["id"] + " review")
        check(r.get("evidence") in EVIDENCE and r.get("path") in PATHS, r["id"] + " evidence or path")
        check(date.fromisoformat(r["as_of"]) <= reviewed, r["id"] + " as_of")
        check((r["path"] == "none") == (r["review"] == "resolved"), r["id"] + " path")
        check(r["found"] and (r.get("need") or r.get("review") == "resolved") and r["refs"], r["id"])
        for ref in r["refs"]:
            if ref["url"]:
                valid(ref["url"])
    for r in d["records"]:
        check("defer" not in r or isinstance(r["defer"], bool), r["id"])
        check(r["items"] and set(r["items"]) <= issues and r["custodian"] in offices, r["id"])
        check(date.fromisoformat(r["from"]) <= reviewed and r["text"].strip(), r["id"])
        check(all(projects[v.split("-")[0]]["name"] == r["project"] for v in r["items"]), r["id"])
        covered.update(r["items"])
    # Only findings that are answered by a records request need a request scope.
    required = {r["id"] for r in d["issues"] if r["path"] == "kora"}
    check(required <= covered, "No record scope for " + str(required - covered))
    record_ids = {r["id"]: r for r in d["records"]}
    claim_ids = set()
    for c in d["claims"]:
        check(c["id"] not in claim_ids and c["records"] and set(c["records"]) <= set(record_ids), c["id"] + " claim records")
        claim_ids.add(c["id"])
        check(all(record_ids[x]["custodian"] == c["office"] for x in c["records"]), c["id"] + " claim office")
        check(c["status"] in CLAIMS and c["label"].strip() and len(c["label"]) <= 60, c["id"] + " claim status or label")
        start, end = date.fromisoformat(c["claimed"]), date.fromisoformat(c["expires"])
        check(start <= reviewed and 0 <= (end - start).days <= 14, c["id"] + " claim dates")
        check(c["status"] != "sent" or c.get("log") in {l["id"] for l in d["log"]}, c["id"] + " sent claim needs a log entry")
    for r in d["log"]:
        check(set(r["items"]) <= issues and r["office"] in offices, r["id"])
        named = r.get("records", [])
        check(isinstance(named, list) and all(x in record_ids and record_ids[x]["custodian"] == r["office"] for x in named),
              r["id"] + " records must be record options of the same office")
        check(set(r["project"]) == {x.split("-")[0] for x in r["items"]}, "Log projects")
        check(r["status"] in ("Draft", "Sent", "Partial reply", "Replied"), "Status")
        check(("reply" in r) == (r["status"] in ("Partial reply", "Replied")), "Reply status")
        check(date.fromisoformat(r["date"]) <= date.fromisoformat(r.get("reply", r["date"])) <= reviewed, "Dates")


def display(day):
    return date.fromisoformat(day).strftime("%b %d, %Y").replace(" 0", " ")


def county_groups(projects):
    """Quick filters for counties with multiple projects, including shared footprints."""
    groups = {}
    for p in projects:
        for name in re.split(r"\s*,\s*(?:and\s+)?|\s+and\s+", p["county"]):
            name = name.strip().removesuffix(" County")
            if name:
                groups.setdefault(name, []).append(p["id"])
    return {name.lower().replace(" ", "-"): (name, ids)
            for name, ids in sorted(groups.items()) if len(ids) > 1}


def build_project_records(config, write):
    d = json.loads((ROOT / "data/project-records.json").read_text(encoding="utf-8"))
    verify(d)
    projects = {p["id"]: p for p in d["projects"]}
    offices = {p["id"]: p["name"] for p in d["offices"]}
    issues, records, logs = d["issues"], d["records"], d["log"]
    names = {k: e(v["name"]) for k, v in projects.items()}

    def ref(r):
        if not r["url"]:
            return f'<span class="onfile">{e(r["label"])} · on file</span>'
        return f'<a href="{e(r["url"])}" target="_blank" rel="noopener noreferrer">{e(r["label"])}</a>'

    def option(r):
        wait = '<small class="wait">Wait for milestone</small>' if r.get("defer") else ''
        return f"""<div class="pick">
        <label><input type="checkbox" data-record="{r['id']}"><span><b>{e(r['title'])}</b>
        <small>{e(offices[r['custodian']])}</small>{wait}</span></label>
        <details><summary>Wording</summary><p>{e(r['text'])}</p>
        <small>From {display(r['from'])} · editable</small>
        {('<p class="note">'+e(r['note'])+'</p>') if r.get('note') else ''}</details></div>"""

    def issue(i, n):
        key = i["id"]
        pid, code = key.split("-")
        area = projects[pid]["county"]
        state = i.get("review")
        badge = REVIEWS[state]
        stage = " · " + STAGES[i["stage"]] if state != "resolved" else ""
        next_label = {"resolved": "Conclusion", "later": "When to revisit"}.get(state, "Still to verify")
        follow_up = f'<h4>{next_label}</h4><p>{e(i["need"])}</p>' if i.get("need") else ""
        options = ''.join(option(r) for r in records if key in r['items'])
        scope = f'<div class="scope js"><h4>Choose records for your own request</h4>{options}</div>' if options else ''
        links = "".join(f'<a href="#log/{l["id"]}">{e(l["status"])} · {display(l["date"])}</a>' for l in logs if key in l["items"])
        return f"""<details class="issue" id="{key}" data-p="{pid}" data-topic="{code}" data-stage="{i['stage']}" {"open" if not n else ""}>
        <summary><span class="badge {state}">{badge}</span>
        <span class="headline"><strong>{e(i['title'])}</strong><small>{names[pid]} · {e(area)} · {key}{stage}</small></span>
        <span class="chevron" aria-hidden="true"></span></summary>
        <div class="finding">
          <h4>What the records show</h4><p>{e(i['found'])}</p>
          <p class="meta" data-evidence="{i['evidence']}" data-path="{i['path']}">{EVIDENCE[i['evidence']]} · as of {display(i['as_of'])} · Next: {PATHS[i['path']]}</p>
          <div class="refs">{' '.join(ref(r) for r in i['refs'])}</div>
          {follow_up}
          {('<div class="related">Request history &nbsp; '+links+'</div>') if links else ''}
          {scope}
          <div class="tools js"><button data-share="{key}" class="link">Copy finding link</button>
          <a href="#compare/{code}">Compare this topic</a></div>
        </div></details>"""

    def entry(l):
        drafts = l["status"] == "Draft"
        note = "Drafted" if drafts else "Sent"
        label = " / ".join(names[p] for p in l["project"])
        linked = "".join(f'<a href="#{key}">{key}</a>' for key in l["items"])
        response = (display(l["reply"]) + " · ") if l.get("reply") else ""
        return f"""<article id="event-{l['id']}" class="event" data-projects="{l['project']}">
        <span class="badge {'M' if drafts else 'R'}">{e(l['status'])}</span>
        <h3>{e(l['title'])}</h3><small>{label} · {e(offices[l['office']])} · {note} {display(l['date'])}</small>
        <p>{e(l['scope'])}</p><p class="reply">{response}{e(l['result'])}</p>
        <div class="refs">Related findings {linked}</div><div class="tools js">
        <button class="link" data-share="log/{l['id']}">Copy entry link</button>
        <a href="#related/{l['id']}">See related requests</a></div></article>"""

    reviewed = display(d["reviewed"])
    n_sent = sum(l["status"] != "Draft" for l in logs)
    totals = {k: sum(i["id"].startswith(k+"-") for i in issues) for k in projects}
    groups = county_groups(d["projects"])
    county_filters = "".join(
        f'<a href="#{e(slug)}" data-filter="{e(slug)}" data-pids="{",".join(ids)}" data-label="{e(name)} County">'
        f'{e(name)} County <span>{sum(totals[p] for p in ids)}</span></a>' for slug, (name, ids) in groups.items())
    county_options = "".join(f'<option value="{e(slug)}">{e(name)} County</option>' for slug, (name, _) in groups.items())
    filters = "".join(f'<a href="#project/{p}" data-filter="{p}">{name} <span>{totals[p]}</span></a>' for p, name in names.items())
    p_options = "".join(f'<option value="{p}">{name}</option>' for p, name in names.items())
    topic_options = "".join(f'<option value="{k}">{e(t)}</option>' for k, t in d["topics"].items())
    step_options = "".join(f'<option value="{k}">{e(t)}</option>' for k, t in STAGES.items())
    review_filters = "".join(f'<button type="button" data-review="{k}">{t} <b>0</b></button>' for k, t in REVIEWS.items())
    style, ws_style, letters, worksheet, page = [f"{file}?v={asset_version('projects/'+file)}" for file in ASSETS]
    json_data = json.dumps(d, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    law = "https://www.kslegislature.gov/b2025_26/laws/045_000_0000_chapter/045_002_0000_article/"
    statutes = " · ".join(f'<a target="_blank" rel="noopener" href="{law}045_002_00{x}_section/045_002_00{x}_k">45-2{x}</a>' for x in (18,19,20,21))
    html = f"""<!doctype html>
<html lang="en"><head>
  <meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
  <meta name="referrer" content="no-referrer">
  <meta http-equiv="Content-Security-Policy" content="default-src 'self'; connect-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-src 'none'">
  <title>Project reviews &amp; KORA requests | Gray County Watch</title>
  <meta name="description" content="Compare Kansas development projects, read the evidence and request history, and draft targeted public records requests by office.">
  <link rel="canonical" href="{e(public_url('projects/',config))}">
  <meta property="og:image" content="{e(public_url('img/og-default.jpg',config))}">
  <link rel="icon" href="../favicon.ico"><link rel="stylesheet" href="{style}"><link rel="stylesheet" href="{ws_style}">
  <script defer src="{letters}"></script><script defer src="{worksheet}"></script><script defer src="{page}"></script>
</head><body>
<a href="#content" class="skip">Skip to reviews</a>
<header><div class="wrap mast"><a class="brand" href="../"><img src="../img/logo-96.webp" width="38" height="38" alt="">Gray County Watch</a>
<div class="sites"><a href="../budget/projects/">Project benefits</a><a href="../kora/">General KORA form</a><a href="../">Home</a></div></div></header>
<div class="intro wrap"><div><div class="eyebrow">Kansas development · Reviewed {reviewed}</div>
<h1>Project reviews</h1><p>Check the evidence, see what’s been requested and build your own Kansas Open Records Act (KORA) request.</p></div>
<img src="prairie.svg" alt="" width="400" height="132"></div>
<nav class="js" aria-label="Project tools"><div class="wrap tabs">
 <a href="#analysis" data-view="analysis">Analysis</a><a href="#compare" data-view="compare">Compare</a>
 <a href="#log" data-view="log">Request log</a><a href="#worksheet" data-view="worksheet">New review</a>
 <a href="#builder" class="primary" data-view="builder">Build request <span id="total">0</span></a>
</div></nav>
<main id="content" class="wrap">
<noscript>Public findings and correspondence summaries appear below. Turn on JavaScript for filters, comparison, worksheets and letter drafting.</noscript>
<section id="analysis" class="view">
<div class="layout"><div>
<div class="filters js"><div id="project-filter">
<div class="county-filters"><a href="#analysis" data-filter="">All projects <span>{len(issues)}</span></a>{county_filters}</div>
<div class="individual-filters">{filters}</div>
<select id="project-picker" aria-label="Choose one project"><option value="">Choose one project</option>{p_options}</select></div>
<div class="controls"><input type="search" aria-label="Search findings and records" id="search" placeholder="Search roads, 811, water…">
<select id="topic" aria-label="Topic"><option value="">All topics</option>{topic_options}</select>
<select id="step" aria-label="Next step"><option value="">All next steps</option>{step_options}</select></div></div>
<div id="focus" hidden></div>
<div id="review-filters" hidden role="group" aria-label="Filter by review status">
<button type="button" data-review="">All <b>0</b></button>{review_filters}
<small id="review-coverage"></small></div>
<div class="summarybar"><span id="number" role="status">{len(issues)} findings</span><div class="js">
<button id="clear" class="link">Reset filters</button><button id="expand" class="link">Expand all</button><button class="link" data-print>Print</button></div></div>
<p id="empty" hidden>No matching findings. Change the search or reset the filters.</p>
<div id="issues">{''.join(issue(i,n) for n,i in enumerate(issues))}</div></div>
<aside class="js"><div class="pin">
<div class="card basket"><h2>Your request</h2>
<p id="pick-count" aria-live="polite">Choose a record in any finding. Each office gets its own draft.</p>
<div id="picked"></div>
<a class="primary full" id="open-builder" href="#builder">Browse all records</a>
<small>Private until you send it. No automatic submission.</small></div>
<div class="card"><h3 id="activity">Request activity</h3>
<p>{n_sent} sent · {sum(bool(l.get('reply')) for l in logs)} partial replies · {len(logs)-n_sent} drafts</p>
<a href="#log">View the request log →</a></div>
<div class="quick"><h4>Quick links</h4>
<a href="#H-C03">Lone Tree Road ownership</a><a href="#P-T03">Pixley’s $10,000 gravel payment</a>
<a href="#T-W01">Thresher water supply</a>
<a href="#G-W01">Sherlock water comparison</a><a href="#finney">Finney County projects</a><a href="triton.html#finney">Triton study map</a><a href="wind-map.html">Kansas wind map</a><a href="property-rights.html">Property rights history</a><a href="terms.html" target="_blank" rel="noopener">Possible contract terms</a><a href="#ford">Ford County projects</a><a id="compare-811" href="#compare/U02">Compare Kansas 811 evidence</a></div>
</div></aside></div></section>
<section id="compare" class="view" hidden><h2>Compare projects</h2><p>Compare the evidence for one topic across projects. This review covers high-priority findings only.</p>
<div class="compare-filters"><label>Comparison topic <select id="compare-topic"><option value="">Choose a topic</option>{topic_options}</select></label>
<label>Project group <select id="compare-group"><option value="">All projects</option>{county_options}</select></label></div>
<div id="matrix"></div><p id="unlisted"></p></section>
<section id="log" class="view">
<div class="heading"><h2>Request log</h2><select class="js" id="log-project" aria-label="Filter request log"><option value="">All projects</option>{county_options}{p_options}</select></div>
<p>This log summarizes reviewed correspondence as of {reviewed}. It omits personal details and private attachments. A related finding can cover more than the original request. Visitors’ letters never appear here.</p>
<div class="log-columns">{''.join('<div><h3>'+label+'</h3>'+''.join(entry(l) for l in logs if (l['status']=='Draft')==draft)+'</div>' for draft,label in [(False,'Sent requests'),(True,'Drafts · unsent')])}</div></section>
<section id="builder" class="view" hidden>
<div class="heading"><h2>Build a KORA request</h2><a href="#analysis">Back to findings</a></div>
<p>Choose existing public records. We combine duplicate selections and group them by the office that keeps them. Check the <a href="#log">request log</a> to avoid repeating a request.</p>
<div class="draft-layout"><div>
<details class="card" id="catalog"><summary id="catalog-label">Browse {len(records)} suggested records</summary>
<div class="controls"><select aria-label="Filter by project" id="menu-project"><option value="">All projects</option>{county_options}{p_options}</select>
<select aria-label="Request timing" id="menu-timing"><option value="">Any timing</option><option value="current">Request now</option><option value="later">Revisit later</option></select>
<input id="menu-search" type="search" aria-label="Search suggested records" placeholder="Search by office or record">
<label class="inline"><input type="checkbox" id="menu-open"> Only records nobody has requested or claimed</label></div>
<div id="choices"></div></details>
<div id="selection" class="card"></div>
<details id="custom" class="card"><summary>Add a custom record</summary>
<div id="custom-fields"></div></details>
</div><div><div class="card"><h3>Letter settings</h3>
<label>Records through <input type="date" id="through" required></label>
<label>Fee limit per office ($)<input inputmode="decimal" id="fee" placeholder="0.00" maxlength="10"></label>
<small>Leave blank to require approval for any fee. A positive amount allows costs up to that limit for each office.</small>
<details><summary>Contact details · optional</summary>
<label>Your name<input id="sender" autocomplete="off" maxlength="100"></label>
<label>Address<input id="address" autocomplete="off" maxlength="220"></label>
<label>Reply email<input id="email" type="email" autocomplete="off" maxlength="200"></label>
<small>Only included in your letter. An agency may request your name, address or a certification. Review any certification yourself.</small></details>
<button id="make" class="primary full">Prepare letters</button>
<button id="wipe" class="link">Clear letters and personal details</button><p role="alert" id="errors"></p></div>
<div class="card"><h3>Before you send</h3><p>The office must act by the end of the third business day after receipt. Production may take longer. Respond promptly to fee inquiries.</p>
<p>Review each draft and use your email app or the agency’s form. The site does not send or save your information. Letters you send may themselves become public records.</p><small>K.S.A. {statutes}</small></div></div></div>
<div id="letters" tabindex="-1"></div></section>
<section id="worksheet" class="view" hidden></section>
</main>
<footer><div class="wrap"><p><b>About this review</b> · Independent analysis of {len(issues)} high-priority questions. An open question does not establish a violation. An on-file citation identifies a reviewed document without a public link. Estimates and signed terms alone cannot establish performance.</p>
<p><a href="../">Gray County Watch</a> · <a href="../directory/">County directory</a> · <a href="../budget/projects/">Benefit tracker</a> · <a href="../kora/">KORA guide</a> · <a href="mailto:graycountywatch@protonmail.com">Suggest a correction</a></p></div></footer>
<div id="toast" role="status" hidden></div>
<script type="application/json" id="data">{json_data}</script></body></html>"""
    write(ROOT / PATH, "\n".join(line.rstrip() for line in html.splitlines()))
