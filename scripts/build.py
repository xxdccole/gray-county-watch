#!/usr/bin/env python3
"""Generate the static Gray County Watch site, feeds, and calendars."""
from __future__ import annotations

import hashlib
import json
import sys
from collections import defaultdict
from datetime import datetime
from html import escape
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent))
import buildstamp  # noqa: E402

if __name__ == "__main__":
    buildstamp.begin()  # before anything that could fail; cleared when the build completes

from common import (  # noqa: E402
    DATA, ROOT, TZ, base_url, is_published, is_tentative, load_config, load_meetings,
    load_schedule, long_date, meeting_bounds, meeting_page_path, meeting_page_url,
    public_url, rel_posix, today_local, write_if_changed,
)
from icsutil import event_summary, google_template_url, utc_stamp, vcalendar, vevent  # noqa: E402

NOW = datetime.now(TZ)
TODAY = today_local().isoformat()
OUTPUTS: dict[str, str] = {}
CHANGED: list[str] = []

# data/build-state.json remembers when each event and feed entry last really
# changed, so a rebuild with no changes reproduces every file byte for byte.
STATE_PATH = DATA / "build-state.json"
STATE: dict = {"events": {}, "feed": {}}


def stamp_for(kind: str, key: str, content: str, first: str, now: str) -> str:
    """Timestamp of the last real change to this item."""
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()[:16]
    prev = OLD_STATE.get(kind, {}).get(key)
    stamp = first if prev is None else (prev["stamp"] if prev["hash"] == digest else now)
    STATE[kind][key] = {"hash": digest, "stamp": stamp}
    return stamp


OLD_STATE: dict = {}


def event_for(m: dict, config: dict) -> str:
    start, end = meeting_bounds(m, config)
    url = meeting_page_url(m, config)
    now = utc_stamp(NOW)
    stamp = stamp_for("events", m["id"], vevent(m, config, start, end, url, "-"), now, now)
    return vevent(m, config, start, end, url, stamp)


def mailto_href(config: dict) -> str:
    mail = config["agendaListMailto"]
    return "mailto:{to}?subject={subject}&body={body}".format(
        to=mail["to"],
        subject=quote(mail["subject"], safe=""),
        body=quote(mail["body"].replace("\\n", "\n"), safe=""),
    )


def html_page(config: dict, title: str, body: str, *, description: str, path: str, og_type: str = "website") -> str:
    url = public_url(path, config)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escape(title)} — {escape(config['name'])}</title>
  <meta name="description" content="{escape(description)}">
  <link rel="canonical" href="{escape(url)}">
  <meta property="og:title" content="{escape(title)}">
  <meta property="og:description" content="{escape(description)}">
  <meta property="og:type" content="{escape(og_type)}">
  <meta property="og:url" content="{escape(url)}">
  <meta property="og:site_name" content="{escape(config['name'])}">
  <meta name="twitter:card" content="summary">
  <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,500;9..144,600&family=Source+Sans+3:wght@400;600;700&display=swap">
  <link rel="stylesheet" href="{escape(public_url('css/style.css', config))}">
  <link rel="alternate" type="application/atom+xml" href="{escape(public_url('feed.xml', config))}">
</head>
<body>
  <header class="site-header">
    <div class="wrap">
      <a class="brand" href="{escape(public_url('', config))}">{escape(config['name'])}<small>Gray County, Kansas</small></a>
      <nav>
        <a href="{escape(public_url('', config))}">Meetings</a>
        <a href="{escape(public_url('schedule/', config))}">Schedule</a>
        <a href="{escape(public_url('about/', config))}">About</a>
        <a class="btn wheat" href="{escape(mailto_href(config))}">Get on the agenda email list</a>
      </nav>
    </div>
  </header>
  {body}
  <footer>
    <div class="wrap">
      <p>Unofficial public archive. Official documents remain on <a href="https://www.grayco.org/meetings">grayco.org</a>. Location: {escape(config['location']['address'])}.</p>
      <p><a href="{escape(public_url('feed.xml', config))}">Atom feed</a> · <a href="{escape(public_url('calendars/all.ics', config))}">Calendar</a></p>
    </div>
  </footer>
</body>
</html>
"""


def write(path: Path, text: str) -> None:
    """Write UTF-8 bytes (no platform newline translation), only if changed."""
    if not text.endswith("\n"):
        text += "\n"
    if path.suffix == ".ics":
        text = text.replace("\r\n", "\n").replace("\n", "\r\n")
    data = text.encode("utf-8")
    rel = rel_posix(path)
    OUTPUTS[rel] = hashlib.sha256(data).hexdigest()
    if write_if_changed(path, data):
        CHANGED.append(rel)


def doc_links(meeting: dict, config: dict) -> str:
    docs = meeting.get("documents") or {}
    parts = []
    for key, label in (("agenda", "Agenda"), ("packet", "Packet"), ("minutes", "Minutes")):
        doc = docs.get(key)
        if not doc or not doc.get("path"):
            continue
        parts.append(f'<a class="pill {key}" href="{escape(public_url(doc["path"], config))}">{escape(label)} (PDF)</a>')
        if doc.get("text_path"):
            parts.append(f'<a class="pill" href="{escape(public_url(doc["text_path"], config))}">{escape(label)} text</a>')
    return " ".join(parts) or '<span class="muted">No documents yet</span>'


def pretty_date(day: str) -> str:
    return long_date(day, weekday=True)


def clock(dt: datetime) -> str:
    return f"{dt.hour % 12 or 12}:{dt.minute:02d} {'AM' if dt.hour < 12 else 'PM'}"


def pretty_time(meeting: dict, config: dict) -> str:
    start, end = meeting_bounds(meeting, config)
    return f"{clock(start)}–{clock(end)}"


def tentative_badge(meeting: dict) -> str:
    return ' <strong class="tentative">Tentative</strong>' if is_tentative(meeting) else ""


def body_label(meeting: dict) -> str:
    return "Planning &amp; Zoning" if meeting.get("body") == "pz" else "County Commission"


def calendar_links(meeting: dict, config: dict, ics_rel: str) -> str:
    start, end = meeting_bounds(meeting, config)
    page = meeting_page_url(meeting, config)
    gcal = google_template_url(
        event_summary(meeting),
        start,
        end,
        f"{event_summary(meeting)}\n{page}",
        meeting.get("location") or config["location"]["address"],
    )
    return (
        f'<a href="{escape(public_url(ics_rel, config))}">Add to calendar (.ics)</a>'
        f' · <a href="{escape(gcal)}">Google Calendar</a>'
    )


def meeting_ics_rel(meeting: dict) -> str:
    if meeting.get("body") == "pz":
        return f"meetings/pz/{meeting['date']}/event.ics"
    return f"meetings/{meeting['date']}/event.ics"


def long_summary_html(meeting: dict) -> str:
    summary = meeting.get("summary") or {}
    path = summary.get("path")
    if not path:
        return ""
    text = (ROOT / path).read_text(encoding="utf-8", errors="replace")
    # drop first heading if present
    lines = text.splitlines()
    if lines and lines[0].startswith("# "):
        lines = lines[1:]
    body = "\n".join(lines).strip()
    # very small markdown: headings and lists
    html_parts = []
    for line in body.splitlines():
        if line.startswith("## "):
            html_parts.append(f"<h3>{escape(line[3:])}</h3>")
        elif line.startswith("- "):
            html_parts.append(f"<li>{escape(line[2:])}</li>")
        elif line.strip() == "":
            html_parts.append("")
        else:
            html_parts.append(f"<p>{escape(line)}</p>")
    # wrap consecutive li
    out, buf = [], []
    def flush():
        nonlocal buf
        if buf:
            out.append("<ul>" + "".join(buf) + "</ul>")
            buf = []
    for part in html_parts:
        if part.startswith("<li>"):
            buf.append(part)
        else:
            flush()
            out.append(part)
    flush()
    return "\n".join(out)


def build_meeting_page(meeting: dict, config: dict) -> None:
    rel = meeting_page_path(meeting)
    ics_rel = meeting_ics_rel(meeting)
    short = (meeting.get("summary") or {}).get("short") or f"{'Tentative: ' if is_tentative(meeting) else ''}{meeting.get('title')} on {pretty_date(meeting['date'])}."
    docs_html = []
    for key, label in (("agenda", "Agenda"), ("packet", "Agenda packet"), ("minutes", "Minutes")):
        doc = (meeting.get("documents") or {}).get(key) or {}
        if not doc.get("path"):
            continue
        extra = ""
        if doc.get("text_path"):
            extra = f' · <a href="{escape(public_url(doc["text_path"], config))}">extracted text</a>'
        source = ""
        if doc.get("source_url"):
            source = f' · <a href="{escape(doc["source_url"])}">county original</a>'
        docs_html.append(
            f'<div class="doc-card"><strong>{escape(label)}</strong><div class="muted">{int(doc.get("bytes") or 0):,} bytes</div>'
            f'<a href="{escape(public_url(doc["path"], config))}">Download PDF</a>{extra}{source}</div>'
        )
    note = meeting.get("schedule_note") if is_tentative(meeting) else None
    note_html = f'<p class="notice">{escape(note)}</p>' if note else ""
    official = f'<p>Official meeting page: <a href="{escape(meeting["source_url"])}">{escape(meeting["source_url"])}</a></p>' if meeting.get("source_url") else ""
    body = f"""
  <main>
    <div class="wrap">
      <p class="kicker">{body_label(meeting)}</p>
      <h1>{escape(meeting.get("title") or "Meeting")}{tentative_badge(meeting)}</h1>
      <p class="muted">{escape(pretty_date(meeting["date"]))} · {escape(pretty_time(meeting, config))} America/Chicago · {escape(meeting.get("location") or config["location"]["address"])}</p>
      <p>{calendar_links(meeting, config, ics_rel)}</p>
      {note_html}
      <div class="summary"><p>{escape(short)}</p></div>
      <h2>Documents</h2>
      <div class="docs">{''.join(docs_html) or '<p class="muted">No agenda or minutes are on file yet.</p>'}</div>
      <h2>Summary</h2>
      <div class="long-summary">{long_summary_html(meeting) or '<p class="muted">A longer summary has not been written yet.</p>'}</div>
      {official}
      <p class="notice">This page is an unofficial archive hosted by Gray County Watch. The county's copy is the official record.</p>
    </div>
  </main>
"""
    write(ROOT / rel, html_page(config, f"{meeting.get('title')} — {meeting['date']}", body, description=short, path=rel, og_type="article"))
    # per-meeting ics
    ev = event_for(meeting, config)
    cal_name = event_summary(meeting)
    write(ROOT / ics_rel, vcalendar(cal_name, [ev], public_url(ics_rel, config)))


def build_index(meetings: list[dict], config: dict) -> None:
    years = sorted({m["date"][:4] for m in meetings}, reverse=True)
    rows = []
    for m in meetings:
        if m.get("body") == "pz" and not any((d or {}).get("sha256") for d in (m.get("documents") or {}).values()) and not (m.get("summary") or {}).get("short"):
            # P&Z dates generated from the published rule live on the schedule/calendar, not the document archive
            continue
        href = public_url(meeting_page_path(m).replace("index.html", ""), config)
        search = " ".join(filter(None, [
            m.get("title"), m["date"], m.get("body"),
            (m.get("summary") or {}).get("short"),
        ]))
        rows.append(
            f'<tr data-meeting-row data-year="{escape(m["date"][:4])}" data-body="{escape(m.get("body") or "bocc")}" data-search="{escape(search)}">'
            f'<td>{escape(m["date"])}</td><td>{body_label(m)}</td>'
            f'<td><a href="{escape(href)}">{escape(m.get("title") or "Meeting")}</a></td>'
            f'<td>{doc_links(m, config)}</td></tr>'
        )
    year_opts = "".join(f'<option value="{y}">{y}</option>' for y in years)
    body = f"""
  <section class="hero">
    <div class="wrap">
      <h1>Gray County Watch</h1>
      <p>{escape(config["tagline"])} Documents go back to January 2018. Summaries are unofficial; the PDFs are the record.</p>
      <div class="actions">
        <a class="btn" href="{escape(public_url('schedule/', config))}">Upcoming schedule &amp; calendars</a>
        <a class="btn secondary" href="{escape(mailto_href(config))}">Get on the agenda email list</a>
      </div>
    </div>
  </section>
  <main>
    <div class="wrap">
      <h2>Meeting archive</h2>
      <div class="filters">
        <input type="search" data-filter-q placeholder="Search titles and summaries" aria-label="Search meetings">
        <select data-filter-year aria-label="Year"><option value="">All years</option>{year_opts}</select>
        <select data-filter-body aria-label="Body"><option value="">All bodies</option><option value="bocc">County Commission</option><option value="pz">Planning &amp; Zoning</option></select>
      </div>
      <p class="muted" data-empty hidden>No meetings match those filters.</p>
      <table>
        <thead><tr><th>Date</th><th>Body</th><th>Meeting</th><th>Documents</th></tr></thead>
        <tbody>
          {''.join(rows)}
        </tbody>
      </table>
    </div>
  </main>
  <script src="{escape(public_url('js/search.js', config))}"></script>
"""
    write(ROOT / "index.html", html_page(config, "Meetings", body, description=config["tagline"], path="index.html"))


def build_schedule(meetings: list[dict], config: dict, schedule: dict) -> None:
    today = TODAY
    bocc_up = [m for m in meetings if m.get("body") != "pz" and m["date"] >= today]
    bocc_up.sort(key=lambda m: m["date"])
    pz_up = [m for m in meetings if m.get("body") == "pz" and m["date"] >= today]
    pz_up.sort(key=lambda m: m["date"])
    rule = (schedule.get("pz") or {}).get("rule_text") or config["pz"]["ruleText"]

    def rows_for(items):
        out = []
        for m in items:
            href = public_url(meeting_page_path(m).replace("index.html", ""), config)
            out.append(
                f'<tr><td>{escape(pretty_date(m["date"]))}</td><td>{escape(pretty_time(m, config))}</td>'
                f'<td><a href="{escape(href)}">{escape(m.get("title") or "Meeting")}</a>{tentative_badge(m)}</td>'
                f'<td>{calendar_links(m, config, meeting_ics_rel(m))}</td></tr>'
            )
        return "".join(out) or '<tr><td colspan="4" class="muted">No upcoming meetings are listed.</td></tr>'

    webcal = lambda rel: public_url(rel, config).replace("https://", "webcal://").replace("http://", "webcal://")
    body = f"""
  <section class="hero">
    <div class="wrap">
      <h1>Meeting schedule</h1>
      <p>A working copy of the county's posted Board of County Commissioners calendar, plus Planning &amp; Zoning dates computed from the rule published on the county Planning &amp; Zoning page. Official listings: <a href="https://www.grayco.org/meetings">Upcoming meetings</a> and <a href="https://www.grayco.org/planning-zoning">Planning &amp; Zoning</a>.</p>
    </div>
  </section>
  <main>
    <div class="wrap">
      <h2>Subscribe to a calendar</h2>
      <p>These .ics feeds are rebuilt whenever this site is updated. Use “subscribe” in your calendar app so time changes stay in sync (events use stable UIDs). Times are America/Chicago, with daylight saving observed.</p>
      <div class="subscribe">
        <a class="btn" href="{escape(public_url('calendars/bocc.ics', config))}">BOCC .ics</a>
        <a class="btn secondary" href="{escape(webcal('calendars/bocc.ics'))}">Subscribe to BOCC</a>
        <a class="btn" href="{escape(public_url('calendars/pz.ics', config))}">P&amp;Z .ics</a>
        <a class="btn secondary" href="{escape(webcal('calendars/pz.ics'))}">Subscribe to P&amp;Z</a>
        <a class="btn wheat" href="{escape(public_url('calendars/all.ics', config))}">Combined .ics</a>
        <a class="btn secondary" href="{escape(webcal('calendars/all.ics'))}">Subscribe to both</a>
      </div>
      <p class="notice">Google Calendar: Settings → Add calendar → From URL, then paste the https .ics link. Apple Calendar and Outlook can use the webcal subscribe links.</p>

      <h2>Board of County Commissioners</h2>
      <p>Regular meetings are typically at 9:00 a.m. in the Commissioners Room. Some sessions run longer; when the county posts an end time, that is what the calendar uses.</p>
      <table>
        <thead><tr><th>Date</th><th>Time</th><th>Meeting</th><th>Calendar</th></tr></thead>
        <tbody>{rows_for(bocc_up)}</tbody>
      </table>

      <h2>Planning &amp; Zoning Committee</h2>
      <p>{escape(rule)} Source: <a href="https://www.grayco.org/planning-zoning">grayco.org/planning-zoning</a>.</p>
      <p class="notice">Individual P&amp;Z meetings are not currently listed on the county Agendas &amp; Minutes table. Dates below marked Tentative follow the published monthly rule, have not been confirmed by a county posting, and may be cancelled; confirm with the Zoning Administrator if a meeting matters to you.</p>
      <table>
        <thead><tr><th>Date</th><th>Time</th><th>Meeting</th><th>Calendar</th></tr></thead>
        <tbody>{rows_for(pz_up)}</tbody>
      </table>
    </div>
  </main>
"""
    write(ROOT / "schedule" / "index.html", html_page(config, "Schedule", body, description="Upcoming Gray County Commission and Planning & Zoning meetings, with calendar feeds.", path="schedule/index.html"))


def build_about(config: dict) -> None:
    body = f"""
  <main>
    <div class="wrap">
      <h1>About Gray County Watch</h1>
      <p>This site hosts Gray County, Kansas Board of County Commissioners agendas and minutes, extracts their text, and adds plain-language summaries so residents can follow what was decided. It is modeled on a living public index, and it keeps copies of the documents themselves.</p>
      <p>Official records live on <a href="https://www.grayco.org/meetings">grayco.org/meetings</a> and <a href="https://www.grayco.org/meetings/recent">/meetings/recent</a>. When a file on the county site changes, this archive keeps the new version and stores the previous one.</p>
      <h2>Get on the agenda email list</h2>
      <p>The county clerk can add you to the list that receives commission agendas. The button opens your own email app; nothing is sent until you click send. It is addressed to {escape(config['clerk']['name'])}, {escape(config['clerk']['title'])}, at <a href="mailto:{escape(config['clerk']['email'])}">{escape(config['clerk']['email'])}</a>, the address published on the official <a href="{escape(config['clerk']['sourceUrl'])}">Elections page</a>.</p>
      <p><a class="btn wheat" href="{escape(mailto_href(config))}">Get on the agenda email list</a></p>
      <h2>Calendars</h2>
      <p>The <a href="{escape(public_url('schedule/', config))}">schedule page</a> offers downloadable and subscribable calendars for the Commission, Planning &amp; Zoning, or both.</p>
    </div>
  </main>
"""
    write(ROOT / "about" / "index.html", html_page(config, "About", body, description="About the Gray County Watch archive.", path="about/index.html"))


def build_year_pages(meetings: list[dict], config: dict) -> None:
    by_year = defaultdict(list)
    for m in meetings:
        by_year[m["date"][:4]].append(m)
    for year, items in by_year.items():
        items = sorted(items, key=lambda m: (m["date"], m.get("body") or ""), reverse=True)
        rows = "".join(
            f'<tr><td>{escape(m["date"])}</td><td>{body_label(m)}</td>'
            f'<td><a href="{escape(public_url(meeting_page_path(m).replace("index.html",""), config))}">{escape(m.get("title") or "Meeting")}</a></td>'
            f'<td>{doc_links(m, config)}</td></tr>'
            for m in items
            if not (m.get("body") == "pz" and not any((d or {}).get("sha256") for d in (m.get("documents") or {}).values()) and not (m.get("summary") or {}).get("short"))
        )
        body = f"""
  <main>
    <div class="wrap">
      <h1>{escape(year)} meetings</h1>
      <table>
        <thead><tr><th>Date</th><th>Body</th><th>Meeting</th><th>Documents</th></tr></thead>
        <tbody>{rows}</tbody>
      </table>
    </div>
  </main>
"""
        write(ROOT / "years" / year / "index.html", html_page(config, f"{year} meetings", body, description=f"Gray County meetings in {year}.", path=f"years/{year}/index.html"))


def build_calendars(meetings: list[dict], config: dict) -> None:
    def events_for(body=None):
        evs = []
        items = meetings if body is None else [m for m in meetings if (m.get("body") or "bocc") == body]
        # include upcoming and recent two years plus all future; keep archive in the body calendars too so subscribers see history
        for m in items:
            evs.append(event_for(m, config))
        return evs

    write(ROOT / "calendars" / "bocc.ics", vcalendar("Gray County Watch — County Commission", events_for("bocc"), public_url("calendars/bocc.ics", config)))
    write(ROOT / "calendars" / "pz.ics", vcalendar("Gray County Watch — Planning & Zoning", events_for("pz"), public_url("calendars/pz.ics", config)))
    write(ROOT / "calendars" / "all.ics", vcalendar("Gray County Watch — All meetings", events_for(None), public_url("calendars/all.ics", config)))


def build_feed_and_sitemap(meetings: list[dict], config: dict) -> None:
    # Newest held meeting first; upcoming meetings appear only once they have a
    # document, and always after the held ones.
    with_docs = [m for m in meetings if any((d or {}).get("sha256") for d in (m.get("documents") or {}).values())]
    held = sorted((m for m in with_docs if m["date"] < TODAY), key=lambda m: m["date"], reverse=True)
    upcoming = sorted((m for m in with_docs if m["date"] >= TODAY), key=lambda m: m["date"])
    entries, stamps = [], []
    for m in held[:150 - len(upcoming)] + upcoming:
        url = meeting_page_url(m, config)
        title = f"{m.get('title')} — {m['date']}"
        short = (m.get("summary") or {}).get("short") or title
        docs = {k: d["sha256"] for k, d in m["documents"].items() if (d or {}).get("sha256")}
        first = max(d["imported_at"] for d in m["documents"].values() if (d or {}).get("sha256"))
        updated = stamp_for("feed", m["id"], json.dumps([url, title, short, docs], sort_keys=True), first,
                            NOW.isoformat(timespec="seconds"))
        stamps.append(updated)
        entries.append(f"""  <entry>
    <title>{escape(title)}</title>
    <link href="{escape(url)}"/>
    <id>{escape(url)}</id>
    <updated>{updated}</updated>
    <summary>{escape(short)}</summary>
  </entry>""")
    # carry forward stamps of entries that have scrolled off, so they stay stable
    for key, val in OLD_STATE.get("feed", {}).items():
        STATE["feed"].setdefault(key, val)
    feed_updated = max(stamps, key=datetime.fromisoformat) if stamps else NOW.isoformat(timespec="seconds")
    feed = f"""<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>{escape(config['name'])}</title>
  <link href="{escape(base_url(config))}"/>
  <link rel="self" href="{escape(public_url('feed.xml', config))}"/>
  <updated>{feed_updated}</updated>
  <id>{escape(base_url(config))}</id>
  <author><name>Gray County Watch</name></author>
{chr(10).join(entries)}
</feed>
"""
    write(ROOT / "feed.xml", feed)
    pages = ["index.html", "schedule/index.html", "about/index.html", "calendars/bocc.ics", "calendars/pz.ics", "calendars/all.ics"]
    years = {m["date"][:4] for m in meetings}
    pages += [f"years/{y}/index.html" for y in sorted(years)]
    pages += [meeting_page_path(m) for m in meetings]
    urls = "\n".join(
        f"  <url><loc>{escape(public_url(p.replace('index.html',''), config))}</loc></url>"
        for p in pages
    )
    write(ROOT / "sitemap.xml", f"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
{urls}
</urlset>
""")
    llms = f"""# {config['name']}

{config['tagline']}

Official county listings: {config['sources']['upcoming']} and {config['sources']['recent']}.
Planning & Zoning rule: {config['sources']['planningZoning']}.

Site: {base_url(config)}
Schedule and calendars: {public_url('schedule/', config)}
Atom feed: {public_url('feed.xml', config)}
ICS: {public_url('calendars/bocc.ics', config)}, {public_url('calendars/pz.ics', config)}, {public_url('calendars/all.ics', config)}
"""
    write(ROOT / "llms.txt", llms)


def prune() -> int:
    """Delete generated pages whose meeting is no longer published."""
    removed = 0
    for top in ("meetings", "years"):
        for path in sorted((ROOT / top).rglob("*")):
            if path.is_file() and path.name in ("index.html", "event.ics") and rel_posix(path) not in OUTPUTS:
                path.unlink()
                removed += 1
                if not any(path.parent.iterdir()):
                    path.parent.rmdir()
    return removed


def published_meetings() -> list[dict]:
    meetings = [m for m in load_meetings().get("meetings") or [] if is_published(m, today_local())]
    return sorted(meetings, key=lambda m: (m["date"], m.get("body") or ""), reverse=True)


def upcoming_ids(meetings: list[dict]) -> list[str]:
    return [m["id"] for m in meetings if m["date"] >= TODAY]


def main() -> None:
    global OLD_STATE
    config = load_config()
    meetings = published_meetings()
    schedule = load_schedule()
    if STATE_PATH.exists():
        OLD_STATE = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    for m in meetings:
        build_meeting_page(m, config)
    build_index(meetings, config)
    build_schedule(meetings, config, schedule)
    build_about(config)
    build_year_pages(meetings, config)
    build_calendars(meetings, config)
    build_feed_and_sitemap(meetings, config)
    removed = prune()
    write(STATE_PATH, json.dumps(STATE, indent=1, sort_keys=True))
    buildstamp.write_manifest(buildstamp.inputs_hash(upcoming_ids(meetings)), OUTPUTS)
    buildstamp.finish()
    print(f"built {len(meetings)} meeting pages; {len(CHANGED)} files changed, {removed} removed")


if __name__ == "__main__":
    main()
