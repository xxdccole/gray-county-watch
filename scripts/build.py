#!/usr/bin/env python3
"""Generate the static Gray County Watch site, feeds, and calendars."""
from __future__ import annotations

import hashlib
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime
from html import escape
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent))
import buildstamp  # noqa: E402

if __name__ == "__main__":
    buildstamp.begin()  # before anything that could fail; cleared when the build completes

from bocc_changes import INACTIVE, validate
from common import (  # noqa: E402
    asset_url,
    DATA, ROOT, TZ, base_url, is_published, is_tentative, load_config, load_meetings,
    load_schedule, long_date, meeting_bounds, meeting_page_path, meeting_page_url,
    public_url, rel_posix, today_local, write_if_changed,
)
from icsutil import event_summary, google_template_url, utc_stamp, vcalendar, vevent  # noqa: E402
from index_minutes import build_indexes  # noqa: E402
from book import PDF_NAME, build_book  # noqa: E402
from project_records import build_project_records  # noqa: E402
from project_benefits import build_projects  # noqa: E402
from property_tax import build_property_tax  # noqa: E402
from budget import build_budget, load_budget  # noqa: E402
from civic import STRIP_MARKER, build_directory, build_kora, related_strip_html, sidebar_html  # noqa: E402

NOW = datetime.now(TZ)
TODAY = today_local().isoformat()
OUTPUTS: dict[str, str] = {}
BOOK_PAGES: list[str] = []
BUDGET_PAGES: list[str] = []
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



def primary_socials(config: dict) -> list[dict]:
    items = [s for s in (config.get("socials") or []) if s.get("url")]
    prim = [s for s in items if s.get("primary")]
    return prim or items[:1]


def official_socials(config: dict) -> list[dict]:
    return [s for s in (config.get("socials") or []) if s.get("url")]


def related_links(config: dict) -> list[dict]:
    return [s for s in (config.get("related") or []) if s.get("url") and s.get("label")]


def follow_link(config: dict) -> dict | None:
    for item in primary_socials(config):
        return item
    return None


def rel_me_links(config: dict) -> str:
    parts = []
    seen = set()
    for item in official_socials(config):
        url = item["url"]
        if url in seen:
            continue
        seen.add(url)
        parts.append(f'  <link rel="me" href="{escape(url)}">')
    return "\n".join(parts)


def social_anchor(item: dict, *, rel_me: bool = False, class_name: str = "", cta: bool = False) -> str:
    rel = ' rel="me external"' if rel_me else ' rel="external"'
    cls = f' class="{class_name}"' if class_name else ""
    if cta:
        label = item.get("followLabel") or item.get("label") or "Social"
    else:
        label = item.get("label") or item.get("followLabel") or "Social"
    return f'<a{cls} href="{escape(item["url"])}"{rel}>{escape(label)}</a>'


def footer_socials(config: dict) -> str:
    official = " · ".join(social_anchor(s, rel_me=True) for s in official_socials(config))
    related = " · ".join(
        f'<a href="{escape(s["url"])}" rel="external">{escape(s["label"])}</a>'
        for s in related_links(config)
    )
    parts = [official] if official else []
    if related:
        parts.append("Related: " + related)
    return " · ".join(parts)


def share_bar(config: dict, url: str, title: str) -> str:
    fb = "https://www.facebook.com/sharer/sharer.php?u=" + quote(url, safe="")
    tweet = "https://twitter.com/intent/tweet?url=" + quote(url, safe="") + "&text=" + quote(title, safe="")
    mail = "mailto:?subject=" + quote(title, safe="") + "&body=" + quote(url + "\n", safe="")
    return (
        '<div class="share" role="group" aria-label="Share this page">'
        f'<a href="{escape(fb)}" rel="noopener noreferrer">Share on Facebook</a>'
        f'<a href="{escape(tweet)}" rel="noopener noreferrer">Share on X</a>'
        f'<a href="{escape(mail)}">Email</a>'
        f'<button type="button" data-copy-link="{escape(url)}">Copy link</button>'
        "</div>"
    )


def from_facebook_section(config: dict) -> str:
    items = [h for h in (config.get("facebookHighlights") or []) if h.get("image")]
    posts = config.get("facebookPosts") or []
    if not items and not posts:
        return ""
    follow = follow_link(config)
    dest = (follow or {}).get("url") or ""
    cards = []
    for h in items:
        stem = h["image"]
        href = h.get("url") or dest
        title = h.get("title") or "From the Facebook page"
        alt = h.get("alt") or title
        src = public_url(stem + ".jpg", config)
        webp = public_url(stem + ".webp", config)
        cards.append(
            f'<article class="fb-card"><a href="{escape(href)}" rel="external">'
            f'<picture><source type="image/webp" srcset="{escape(webp)}">'
            f'<img src="{escape(src)}" alt="{escape(alt)}" loading="lazy" width="1200"></picture>'
            f'<p>{escape(title)}</p></a></article>'
        )
    recent = []
    for post in sorted(posts, key=lambda p: p["date"], reverse=True)[:4]:
        date = datetime.strptime(post["date"], "%Y-%m-%d")
        if not post["url"].startswith("https://www.facebook.com/"):
            raise ValueError("Expected a public Facebook post URL")
        recent.append(
            f'<article class="fb-update"><time datetime="{date.date()}">{date:%b} {date.day}, {date.year}</time>'
            f'<h3><a href="{escape(post["url"])}" rel="external">{escape(post["title"])}</a></h3>'
            f'<p>{escape(post["summary"])}</p></article>'
        )
    updates = '<div class="fb-updates">' + "".join(recent) + '</div>' if recent else ""
    follow_html = (
        f'<p><a class="btn secondary" href="{escape(dest)}" rel="me external">'
        f'{escape((follow or {}).get("followLabel") or "Follow on Facebook")}</a></p>'
        if dest else ""
    )
    return (
        '<section class="from-facebook" aria-labelledby="from-facebook-heading">'
        '<div class="wrap">'
        '<h2 id="from-facebook-heading">Latest from Gray County Watch on Facebook</h2>'
        f'{updates}{follow_html}'
        '<details><summary>Earlier Facebook graphics</summary>'
        f'<div class="fb-grid">{"".join(cards)}</div></details>'
        "</div></section>"
    )


def html_page(
    config: dict, title: str, body: str, *, description: str, path: str,
    og_type: str = "website", og_image: str | None = None, banner: str = "", page_css: str = "",
) -> str:
    extra_css = f'\n  <link rel="stylesheet" href="{escape(asset_url(page_css, config))}">' if page_css else ""
    url = public_url(path, config)
    image = public_url(og_image or "img/og-default.jpg", config)
    follow = follow_link(config)
    logo_webp = public_url("img/logo-96.webp", config)
    logo_jpg = public_url("img/logo-96.jpg", config)
    follow_nav = ""
    if follow:
        follow_nav = (
            f'<a class="follow" href="{escape(follow["url"])}" rel="me external">'
            f'{escape(follow.get("followLabel") or follow.get("label") or "Follow")}</a>'
        )
    contact = config.get("contactEmail")
    contact_html = (
        f' Contact: <a href="mailto:{escape(contact)}">{escape(contact)}</a>' if contact else ""
    )
    footer_links = footer_socials(config)
    me_tags = rel_me_links(config)
    cut = body.find("<main")
    lead, content = (body[:cut], body[cut:]) if cut != -1 else ("", body)
    strip = related_strip_html(config)
    if STRIP_MARKER in content:
        content = content.replace(STRIP_MARKER, strip, 1)
    else:
        content = strip + content
    body = (f'{lead}<div class="layout"><a class="skip-link" href="#related-pages">Skip to related pages and quick links</a>'
            f'<div class="layout-main" id="content">{content}</div>'
            f'{sidebar_html(config)}\n  </div>')
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escape(title)} — {escape(config['name'])}</title>
  <meta name="description" content="{escape(description)}">
  <link rel="canonical" href="{escape(url)}">
  <link rel="icon" href="{escape(public_url('favicon.ico', config))}" sizes="any">
  <link rel="icon" type="image/png" sizes="32x32" href="{escape(public_url('img/favicon-32.png', config))}">
  <link rel="apple-touch-icon" href="{escape(public_url('img/apple-touch-icon.png', config))}">
  <meta property="og:title" content="{escape(title)}">
  <meta property="og:description" content="{escape(description)}">
  <meta property="og:type" content="{escape(og_type)}">
  <meta property="og:url" content="{escape(url)}">
  <meta property="og:site_name" content="{escape(config['name'])}">
  <meta property="og:image" content="{escape(image)}">
  <meta property="og:image:width" content="1200">
  <meta property="og:image:height" content="630">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{escape(title)}">
  <meta name="twitter:description" content="{escape(description)}">
  <meta name="twitter:image" content="{escape(image)}">
{me_tags}
  <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,500;9..144,600&family=Source+Sans+3:wght@400;600;700&display=swap">
  <link rel="stylesheet" href="{escape(asset_url('css/style.css', config))}">{extra_css}
  <link rel="alternate" type="application/atom+xml" href="{escape(public_url('feed.xml', config))}">
</head>
<body>{banner}
  <header class="site-header">
    <div class="wrap">
      <a class="brand" href="{escape(public_url('', config))}">
        <picture>
          <source type="image/webp" srcset="{escape(logo_webp)}">
          <img class="brand-logo" src="{escape(logo_jpg)}" width="52" height="52" alt="">
        </picture>
        <span>{escape(config['name'])}<small>{escape(config.get('tagline') or 'Gray County, Kansas')}</small></span>
      </a>
      <nav>
        <a href="{escape(public_url('', config))}">Home</a>
        <a href="{escape(public_url('meetings/', config))}">Meetings</a>
        <a href="{escape(public_url('book/', config))}">Book</a>
        <a href="{escape(public_url('topics/', config))}">Index</a>
        <a href="{escape(public_url('budget/', config))}">Budget</a>
        <a href="{escape(public_url('schedule/', config))}">Schedule</a>
        <a href="{escape(public_url('kora/', config))}">KORA</a>
        <a href="{escape(public_url('directory/', config))}">Directory</a>
        <a href="{escape(public_url('about/', config))}">About</a>
        {follow_nav}
        <a class="btn wheat" href="{escape(mailto_href(config))}">Get on the agenda email list</a>
      </nav>
    </div>
  </header>
  {body}
  <footer>
    <div class="wrap">
      <p>Unofficial public archive. Official documents remain on <a href="https://www.grayco.org/meetings">grayco.org</a>. Location: {escape(config['location']['address'])}.{contact_html}</p>
      <p>{footer_links}</p>
      <p><a href="{escape(public_url('feed.xml', config))}">Atom feed</a> · <a href="{escape(public_url('calendars/all.ics', config))}">Calendar</a></p>
    </div>
  </footer>
  <script src="{escape(asset_url('js/share.js', config))}"></script>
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


def change_notice(meeting: dict, config: dict) -> str:
    def link(day):
        href = public_url(f"meetings/{day}/", config)
        return f'<a href="{escape(href)}">{escape(long_date(day))}</a>'

    status = meeting.get("status")
    if status == "rescheduled":
        return f'Rescheduled to {link(meeting["rescheduled_to"])}.'
    if status == "cancelled":
        return "This meeting was cancelled."
    if status == "unconfirmed":
        return "This date no longer appears on the county schedule. The change is under review."
    if meeting.get("rescheduled_from"):
        return f'Originally scheduled for {link(meeting["rescheduled_from"])}.'
    if meeting.get("body") == "bocc" and meeting["date"] < TODAY:
        if status == "scheduled":
            return "The scheduled date has passed. GCW has yet to verify whether the meeting took place."
        if not (meeting.get("documents") or {}).get("minutes"):
            return "Awaiting minutes."
    return ""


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
    if meeting.get("body") == "bocc" and not docs.get("minutes"):
        parts.append('<span class="muted">Awaiting minutes</span>')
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
    inactive = meeting.get("status") in INACTIVE
    notice = change_notice(meeting, config)
    if inactive:
        short = event_summary(meeting)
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
    if notice:
        note_html += f'<p class="notice">{notice}</p>'
    if not inactive:
        docs_html = docs_html or ['<p class="muted">No agenda or minutes are on file yet.</p>']
    documents = '<h2>Documents</h2>\n      <div class="docs">' + "".join(docs_html) + "</div>" if docs_html else ""
    overview = "" if inactive else f'<div class="summary"><p>{escape(short)}</p></div>'
    summary = "" if inactive else '<h2>Summary</h2>\n      <div class="long-summary">' + (
        long_summary_html(meeting) or '<p class="muted">A longer summary has not been written yet.</p>') + "</div>"
    official = f'<p>Official meeting page: <a href="{escape(meeting["source_url"])}">{escape(meeting["source_url"])}</a></p>' if meeting.get("source_url") else ""
    if inactive:
        official = ""
    add = note_html if inactive else f"<p>{calendar_links(meeting, config, ics_rel)}</p>"
    if inactive:
        note_html = ""
    body = f"""
  <main>
    <div class="wrap">
      <p class="kicker">{body_label(meeting)}</p>
      <h1>{escape(meeting.get("title") or "Meeting")}{tentative_badge(meeting)}</h1>
      <p class="muted">{escape(pretty_date(meeting["date"]))} · {escape(pretty_time(meeting, config))} America/Chicago · {escape(meeting.get("location") or config["location"]["address"])}</p>
      {add}
      {share_bar(config, meeting_page_url(meeting, config), event_summary(meeting))}
      {("<p>" + social_anchor(follow_link(config), rel_me=True, class_name="btn secondary", cta=True) + "</p>") if follow_link(config) else ""}
      {note_html}
      {overview}
      {documents}
      {summary}
      {official}
      <p class="notice">This page is an unofficial archive hosted by Gray County Watch. The county's copy is the official record.</p>
    </div>
  </main>
"""
    if inactive:
        body = "\n".join(line for line in body.split("\n") if not line.isspace())
    write(ROOT / rel, html_page(config, f"{meeting.get('title')} — {meeting['date']}", body, description=short, path=rel, og_type="article"))
    # per-meeting ics
    ev = event_for(meeting, config)
    cal_name = event_summary(meeting)
    write(ROOT / ics_rel, vcalendar(cal_name, [ev], public_url(ics_rel, config)))


def is_placeholder_pz(meeting: dict) -> bool:
    return (
        meeting.get("body") == "pz"
        and not any((d or {}).get("sha256") for d in (meeting.get("documents") or {}).values())
        and not (meeting.get("summary") or {}).get("short")
    )


def held_archive_meetings(meetings: list[dict]) -> list[dict]:
    """Minutes listing: held meetings with date <= today, no bare P&Z placeholders."""
    return [m for m in meetings if m["date"] <= TODAY and not is_placeholder_pz(m)
            and (m.get("body") != "bocc" or m.get("status") == "held")]


def year_links(config: dict, years: list[str]) -> str:
    return "".join(
        f'<li><a href="{escape(public_url(f"years/{y}/", config))}">{escape(y)}</a></li>'
        for y in years
    )


def index_pin(config: dict, years: list[str]) -> str:
    return f"""
      {STRIP_MARKER}
      <section id="indexes" class="indexes" aria-labelledby="indexes-heading">
        <h2 id="indexes-heading">Index</h2>
        <div class="index-pin">
          <article class="index-card">
            <h3>Meeting archive</h3>
            <p><a href="{escape(public_url('meetings/', config))}">Search meetings</a> or browse by year.</p>
            <ul class="year-links">{year_links(config, years)}</ul>
          </article>
          <article class="index-card" id="county-budget">
            <h3>County budget</h3>
            <p>Compare adopted budgets with reported spending and payments approved at meetings.</p>
            <p><a href="{escape(public_url('budget/', config))}">Open the budget tracker</a></p>
          </article>
          <article class="index-card book-card">
            <h3>The Minutes Book</h3>
            <p>Every commission meeting summarized in plain prose, in yearly chapters, with a full table of contents and a printable PDF.</p>
            <p><a href="{escape(public_url('book/', config))}">Open the book</a></p>
          </article>
          <article class="index-card">
            <h3>Topic index</h3>
            <p>Browse the minutes by subject, including energy projects, conditional use permits, roads, budget, and zoning.</p>
            <p><a href="{escape(public_url('topics/', config))}">Open the topic index</a></p>
          </article>
          <article class="index-card">
            <h3>Resolutions and ordinances</h3>
            <p>Resolutions and ordinances recorded in the minutes, with votes when those could be extracted.</p>
            <p><a href="{escape(public_url('resolutions/', config))}">Open the resolutions index</a></p>
          </article>
          <article class="index-card">
            <h3>Development benefits and taxes</h3>
            <p>Check project estimates against county records and calculate how a levy splits among local taxing bodies.</p>
            <p><a href="{escape(public_url('budget/property-tax/', config))}">Review property tax claims</a> · <a href="{escape(public_url('budget/projects/', config))}">Track project benefits</a></p>
          </article>
          <article class="index-card" id="second-bid">
            <h3>Solar lease calculator</h3>
            <p>Try the Thresher Solar example or compare two lease offers over 25 or 50 years.</p>
            <p><a href="{escape(public_url('second-bid/', config))}">Compare bids</a> · <a href="{escape(public_url('second-bid/sources/', config))}">Sources &amp; math</a></p>
          </article>
          <article class="index-card">
            <h3>KORA request generator</h3>
            <p>Write a Kansas Open Records Act request to a Gray County office in your browser. Nothing is stored or sent.</p>
            <p><a href="{escape(public_url('kora/', config))}">Build a request</a></p>
          </article>
          <article class="index-card">
            <h3>County directory</h3>
            <p>Official county offices and their published email addresses, including who receives open records requests.</p>
            <p><a href="{escape(public_url('directory/', config))}">Open the directory</a></p>
          </article>
        </div>
      </section>
"""


def meeting_href(meeting: dict, config: dict) -> str:
    return public_url(meeting_page_path(meeting).replace("index.html", ""), config)


def build_topic_pages(meetings: list[dict], config: dict, index: dict) -> None:
    toc = []
    sections = []
    for topic in index.get("topics") or []:
        toc.append(
            f'<li><a href="#{escape(topic["id"])}">{escape(topic["label"])}</a> '
            f'<span class="muted">({len(topic["meetings"])})</span></li>'
        )
        items = []
        for row in topic["meetings"]:
            href = public_url(meeting_page_path(row).replace("index.html", ""), config)
            snippet = (row.get("snippets") or [""])[0]
            src = " (agenda)" if row.get("source") == "agenda" else ""
            items.append(
                f'<li><a href="{escape(href)}">{escape(row["date"])} — {escape(row.get("title") or "Meeting")}</a>'
                f"{escape(src)}"
                + (f'<div class="res-meta">{escape(snippet)}</div>' if snippet else "")
                + "</li>"
            )
        sections.append(
            f'<section id="{escape(topic["id"])}">'
            f'<h2>{escape(topic["label"])}</h2>'
            f'<p class="muted">{escape(topic.get("blurb") or "")} {len(topic["meetings"])} meetings.</p>'
            f'<ul>{"".join(items)}</ul>'
            "</section>"
        )
    body = f"""
  <main>
    <div class="wrap">
      <h1>Topic index</h1>
      <p>Subjects found in the official Gray County Commission minutes (and agendas when minutes are not yet on file), 2018 to the present. Each date links to the meeting page. This index is generated from the document text; the PDFs remain the official record.</p>
      <ul class="topic-list">{"".join(toc)}</ul>
      {"".join(sections)}
    </div>
  </main>
"""
    write(ROOT / "topics" / "index.html", html_page(
        config, "Topic index", body,
        description="Index of topics in Gray County Commission minutes, 2018 to the present.",
        path="topics/index.html",
    ))


def build_resolutions_page(meetings: list[dict], config: dict, index: dict) -> None:
    rows = []
    items = sorted(index.get("resolutions") or [], key=lambda r: (r["date"], r["kind"], r["number"]), reverse=True)
    for r in items:
        href = public_url(meeting_page_path(r).replace("index.html", ""), config)
        vote = r.get("vote") or {}
        if vote:
            result = vote.get("result") or ""
            vote_txt = f'{vote.get("moved_by") or ""} moved; {vote.get("seconded_by") or ""} seconded'
            if result:
                vote_txt += f"; {result}"
            vote_txt = vote_txt.replace("The motion ", "motion ").rstrip(".") + "."
        else:
            vote_txt = ""
        title = r.get("title") or ""
        meeting_label = r.get("meeting_title") or "Meeting"
        rows.append(
            f'<tr><td>{escape(r["date"])}</td>'
            f'<td>{escape(r["kind"])} {escape(r["number"])}</td>'
            f'<td>{escape(title)}</td>'
            f'<td class="res-meta">{escape(vote_txt)}</td>'
            f'<td><a href="{escape(href)}">{escape(meeting_label)}</a></td></tr>'
        )
    body = f"""
  <main>
    <div class="wrap">
      <h1>Resolutions and ordinances</h1>
      <p>Resolutions and ordinances mentioned in the official minutes, 2018 to the present. Vote language is included when a mover, seconder, and outcome could be extracted from the same meeting text. The PDFs remain the official record.</p>
      <table class="res-table">
        <thead><tr><th>Date</th><th>Number</th><th>Title</th><th>Vote</th><th>Meeting</th></tr></thead>
        <tbody>{"".join(rows) or '<tr><td colspan="5" class="muted">No resolutions were extracted from the minutes on file.</td></tr>'}</tbody>
      </table>
    </div>
  </main>
"""
    write(ROOT / "resolutions" / "index.html", html_page(
        config, "Resolutions and ordinances", body,
        description="Index of resolutions and ordinances recorded in Gray County Commission minutes.",
        path="resolutions/index.html",
    ))


def archive_quarter(date: str) -> str:
    return f"{date[:4]}-Q{(int(date[5:7]) - 1) // 3 + 1}"


def build_meeting_archive(archive: list[dict], config: dict, years: list[str]) -> None:
    quarter_rows: dict[str, list[str]] = defaultdict(list)
    for m in archive:
        href = public_url(meeting_page_path(m).replace("index.html", ""), config)
        search = " ".join(filter(None, [
            m.get("title"), m["date"], m.get("body"), m.get("rescheduled_from"),
            (m.get("summary") or {}).get("short"),
        ]))
        moved = f'<br><small>{change_notice(m, config)}</small>' if m.get("rescheduled_from") else ""
        quarter_rows[archive_quarter(m["date"])].append(
            f'<tr data-meeting-row data-year="{escape(m["date"][:4])}" data-body="{escape(m.get("body") or "bocc")}" data-search="{escape(search)}">'
            f'<td>{escape(m["date"])}</td><td>{body_label(m)}</td>'
            f'<td><a href="{escape(href)}">{escape(m.get("title") or "Meeting")}</a>{moved}</td>'
            f'<td>{doc_links(m, config)}</td></tr>'
        )
    periods = sorted(quarter_rows, reverse=True)
    latest = periods[0] if periods else ""
    rows = quarter_rows.get(latest, [])
    ranges = ("Jan–Mar", "Apr–Jun", "Jul–Sep", "Oct–Dec")

    def period_option(key: str, label: str, items: list[str]) -> str:
        rel = f"data/meeting-archive/{key}.json"
        payload = json.dumps({"period": key, "rows": "".join(items)}, ensure_ascii=False)
        write(ROOT / rel, payload)
        version = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:10]
        url = public_url(rel, config) + "?v=" + version
        selected = " selected" if key == latest else ""
        return (f'<option value="{escape(key)}" data-url="{escape(url)}"{selected}>'
                f'{escape(label)} ({len(items)})</option>')

    period_opts = "".join(
        period_option(key, f"{key[:4]} — {key[-2:]} ({ranges[int(key[-1]) - 1]})", quarter_rows[key])
        for key in periods
    )
    if periods:
        period_opts += period_option("all", "All quarters (full archive)",
                                    [row for key in periods for row in quarter_rows[key]])
    body = f"""
  <main>
    <div class="wrap meeting-archive">
      <p class="kicker">Gray County Watch</p>
      <h1>Meeting archive</h1>
      <p class="muted">Held meetings through {escape(long_date(TODAY))}. See the <a href="{escape(public_url('schedule/', config))}">full schedule</a> for upcoming meetings.</p>
      <div class="filters">
        <select data-filter-period data-default-period="{escape(latest)}" aria-label="Meeting quarter">{period_opts}</select>
        <input type="search" data-filter-q placeholder="Search selected period" aria-label="Search meetings in selected period">
        <select data-filter-body aria-label="Body"><option value="">All bodies</option><option value="bocc">County Commission</option><option value="pz">Planning &amp; Zoning</option></select>
      </div>
      <p class="muted">Choose a quarter to load its meetings, or All quarters to search the full archive.</p>
      <div class="archive-years">Browse by year <ul class="year-links">{year_links(config, years)}</ul></div>
      <p class="muted" data-archive-status role="status"></p>
      <button type="button" data-archive-retry hidden>Retry loading meetings</button>
      <p class="muted" data-empty hidden>No meetings match those filters.</p>
      <div class="table-scroll"><table data-archive-table>
        <thead><tr><th>Date</th><th>Body</th><th>Meeting</th><th>Documents</th></tr></thead>
        <tbody data-archive-rows>
          {''.join(rows)}
        </tbody>
      </table></div>
    </div>
  </main>
  <script src="{escape(asset_url('js/search.js', config))}"></script>
"""
    write(ROOT / "meetings" / "index.html", html_page(
        config, "Meeting archive", body,
        description="Find Gray County Commission and Planning & Zoning agendas and minutes by date, keyword or meeting body.",
        path="meetings/index.html",
    ))


def scheduled_meetings(meetings: list[dict], config: dict) -> list[dict]:
    """Use the same active dates and local start times on Home and Schedule."""
    return sorted(
        (m for m in meetings if m["date"] >= TODAY and m.get("status") not in INACTIVE
         and m.get("status") != "held"),
        key=lambda m: meeting_bounds(m, config)[0],
    )


def upcoming_preview(upcoming: list[dict], config: dict) -> str:
    rows = []
    for m in upcoming[:2]:
        start, _ = meeting_bounds(m, config)
        when = f"{start:%a, %b} {start.day}, {start.year} · {clock(start)} CT"
        docs = m.get("documents") or {}
        agenda = '<small class="muted">No agenda on file</small>'
        for key, label in (("agenda", "Agenda"), ("packet", "Agenda packet")):
            doc = docs.get(key) or {}
            if doc.get("path"):
                url = public_url(doc["path"], config)
                label += " (PDF)"
            elif (doc.get("source_url") or "").startswith("https://www.grayco.org/"):
                url = doc["source_url"]
            else:
                continue
            agenda = (f'<a class="pill agenda" href="{escape(url)}" '
                      f'aria-label="{label} for {body_label(m)}, {long_date(m["date"])}">{label}</a>')
            break
        rows.append(
            f'<div class="preview-row"><div><a href="{escape(meeting_page_url(m, config))}">'
            f'{body_label(m)}</a>{tentative_badge(m)}<br>'
            f'<time datetime="{start.isoformat(timespec="minutes")}">{when}</time></div>{agenda}</div>'
        )
    return "".join(rows) or '<p>No upcoming meetings are listed.</p>'


def featured_card(archive: list[dict], upcoming: list[dict], config: dict) -> str:
    """Render short previews from the same records as the archive and budget tracker."""
    def link(path: str, label: str, value: str) -> str:
        return (f'<a class="preview-row" href="{escape(public_url(path, config))}">'
                f'<span>{label}</span><strong>{value}</strong></a>')

    recent = "".join(
        link(meeting_page_path(m).removesuffix("index.html"), body_label(m), long_date(m["date"]))
        for m in archive[:2]
    )
    budgets = (load_budget() or {}).get("budgets", {})
    published = sorted((y for y, b in budgets.items() if b.get("published")), reverse=True)
    totals = "".join(
        link(f"budget/#budget-{year}", f"{year} adopted", f"${budgets[year]['total_authority']:,}")
        for year in published[:2]
    )
    chapters = Counter(
        m["date"][:4] for m in archive if m.get("body", "bocc") == "bocc"
        and any((m.get("documents") or {}).get(k) for k in ("agenda", "minutes"))
    )
    book = "".join(
        link(f"book/{year}/", f"{year} chapter", f"{count} meeting{'s' if count != 1 else ''}")
        for year, count in sorted(chapters.items(), reverse=True)[:2]
    )
    example = ('<div class="preview-row"><span>160 acres</span><strong>+$100 per acre each year</strong></div>'
               '<div class="preview-row"><span>25 years</span><strong>+$400,000 gross rent</strong></div>')
    previews = [
        ("Next up", "Upcoming meetings", upcoming_preview(upcoming, config), "schedule/", "View the full schedule"),
        ("Recent", "Recent meetings", recent, "meetings/", "Search the meeting archive"),
        ("Budget", "County budget authority", totals, "budget/", "Open the budget tracker"),
        ("Solar", "Solar lease example", example, "second-bid/", "Compare lease offers"),
        ("Book", "The Minutes Book", book, "book/", "Read all chapters"),
    ]
    buttons, panels = [], []
    for i, (label, heading, rows, path, action) in enumerate(previews):
        buttons.append(f'<button type="button" data-pick title="{heading}" aria-controls="preview-{i}" '
                       f'aria-pressed="{str(i == 0).lower()}">{label}</button>')
        active = " data-active" if i == 0 else ""
        panels.append(
            f'<div id="preview-{i}" data-panel{active}><h2>{heading}</h2>{rows}'
            f'<a class="preview-more" href="{escape(public_url(path, config))}">'
            f'{action} <span aria-hidden="true">→</span></a></div>'
        )
    return f"""
      <section id="featured" aria-label="Explore Gray County Watch" aria-roledescription="carousel">
        <div class="preview-controls" hidden>
          <button type="button" data-rotate aria-label="Pause previews" title="Pause previews"></button>
          {''.join(buttons)}
        </div>
        <div class="preview-pages" aria-live="off">{''.join(panels)}</div>
      </section>"""


def build_index(archive: list[dict], upcoming: list[dict], config: dict, years: list[str]) -> None:
    follow = follow_link(config)
    follow_btn = (
        f'<a class="btn secondary" href="{escape(follow["url"])}" rel="me external">'
        f'{escape(follow.get("followLabel") or "Follow on Facebook")}</a>'
        if follow else ""
    )
    intro = config.get("description") or config.get("tagline") or ""
    banner = f"""
  <picture>
    <source type="image/webp" srcset="{escape(public_url('img/banner-960.webp', config))} 960w, {escape(public_url('img/banner.webp', config))} 1600w" sizes="100vw">
    <source type="image/jpeg" srcset="{escape(public_url('img/banner-960.jpg', config))} 960w, {escape(public_url('img/banner.jpg', config))} 1600w" sizes="100vw">
    <img class="hero-media" src="{escape(public_url('img/banner-960.jpg', config))}" width="1600" height="609" alt="Gray County Watch cover: a county road at sunrise, with the words People, Land, Facts, Accountability.">
  </picture>"""
    body = f"""
  <section class="hero hero-banner">
    <div class="wrap home-intro">
      <div class="intro-copy">
        <p class="kicker">{escape(config.get("tagline") or "")}</p>
        <h1>Gray County Watch</h1>
        <p>{escape(intro)} Documents go back to January 2018. Summaries are unofficial; the PDFs are the record.</p>
        <div class="actions">
          <a class="btn" href="{escape(public_url('schedule/', config))}">Upcoming schedule &amp; calendars</a>
          <a class="btn secondary" href="{escape(public_url('projects/', config))}">Project reviews &amp; KORA</a>
          {follow_btn}
          <a class="btn secondary" href="{escape(mailto_href(config))}">Get on the agenda email list</a>
        </div>
      </div>
      {featured_card(archive, upcoming, config)}
    </div>
  </section>
  {from_facebook_section(config)}
  <main>
    <div class="wrap">
      {index_pin(config, years)}
    </div>
  </main>
  <script src="{escape(asset_url('js/featured.js', config))}"></script>
"""
    write(ROOT / "index.html", html_page(config, "Home", body, description=config.get("description") or config["tagline"], path="index.html", banner=banner))


def build_schedule(meetings: list[dict], upcoming: list[dict], config: dict, schedule: dict) -> None:
    today = TODAY
    bocc_up = [m for m in upcoming if m.get("body") != "pz"]
    pz_up = [m for m in upcoming if m.get("body") == "pz"]
    changed = []
    for m in meetings:
        if m["body"] == "bocc" and (m.get("status") in INACTIVE
                                    or (m.get("status") == "scheduled" and m["date"] < today)):
            changed.append(f'<li><a href="{escape(meeting_page_url(m, config))}">{long_date(m["date"])}</a>'
                           f' · {change_notice(m, config)}</li>')
    changes = "<h3>Schedule changes and dates under review</h3><ul>" + "".join(changed) + "</ul>" if changed else ""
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
      {changes}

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
      <h2>Contact</h2>
      <p>Public contact: <a href="mailto:{escape(config['contactEmail'])}">{escape(config['contactEmail'])}</a>.</p>
      <h2>Follow</h2>
      <ul class="plain-list">
        {"".join(f'<li>{social_anchor(s, rel_me=True, cta=True)}</li>' for s in official_socials(config))}
      </ul>
      <h2>Related</h2>
      <p class="muted">Independent pages we point to from this site.</p>
      <ul class="plain-list">
        {"".join(f'<li><a href="{escape(s["url"])}" rel="external">{escape(s["label"])}</a></li>' for s in related_links(config))}
      </ul>
      <h2>Calendars</h2>
      <p>The <a href="{escape(public_url('schedule/', config))}">schedule page</a> offers downloadable and subscribable calendars for the Commission, Planning &amp; Zoning, or both.</p>
    </div>
  </main>
"""
    write(ROOT / "about" / "index.html", html_page(config, "About", body, description="About the Gray County Watch archive.", path="about/index.html"))


def build_year_pages(meetings: list[dict], config: dict) -> None:
    by_year = defaultdict(list)
    for m in held_archive_meetings(meetings):
        by_year[m["date"][:4]].append(m)
    for year, items in by_year.items():
        items = sorted(items, key=lambda m: (m["date"], m.get("body") or ""), reverse=True)
        rows = "".join(
            f'<tr><td>{escape(m["date"])}</td><td>{body_label(m)}</td>'
            f'<td><a href="{escape(public_url(meeting_page_path(m).replace("index.html",""), config))}">{escape(m.get("title") or "Meeting")}</a></td>'
            f'<td>{doc_links(m, config)}</td></tr>'
            for m in items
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
    with_docs = [m for m in meetings if m.get("status") not in INACTIVE and any((d or {}).get("sha256") for d in (m.get("documents") or {}).values())]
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
    pages = ["index.html", "meetings/index.html", "schedule/index.html", "about/index.html", "topics/index.html", "resolutions/index.html",
             "book/index.html", "book/all/index.html", *BOOK_PAGES, "projects/index.html", "kora/index.html", "directory/index.html", *BUDGET_PAGES, "calendars/bocc.ics", "calendars/pz.ics", "calendars/all.ics"]
    years = {m["date"][:4] for m in held_archive_meetings(meetings)}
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
    desc = config.get("description") or config["tagline"]
    tag = config.get("tagline") or ""
    tag_line = f"{tag}\n\n" if tag and tag != desc else ""
    llms = f"""# {config['name']}

{tag_line}{desc}

Official county listings: {config['sources']['upcoming']} and {config['sources']['recent']}.
Planning & Zoning rule: {config['sources']['planningZoning']}.

Site: {base_url(config)}
Meeting archive: {public_url('meetings/', config)}
Schedule and calendars: {public_url('schedule/', config)}
Atom feed: {public_url('feed.xml', config)}
ICS: {public_url('calendars/bocc.ics', config)}, {public_url('calendars/pz.ics', config)}, {public_url('calendars/all.ics', config)}
Topic index: {public_url('topics/', config)}
Project benefit tracker: {public_url('budget/projects/', config)}
Development tax claims and historical levy worksheet: {public_url('budget/property-tax/', config)}
Budget tracker (adopted budgets, payments approved in minutes, dollar actions): {public_url('budget/', config)}
Budget data (JSON): {public_url('data/budget.json', config)}
Resolutions index: {public_url('resolutions/', config)}
Minutes Book (every meeting summarized, by year): {public_url('book/', config)}
Minutes Book PDF: {public_url('book/' + PDF_NAME, config)}
Project reviews and KORA request log: {public_url('projects/', config)}
KORA request generator: {public_url('kora/', config)}
County directory (official contacts): {public_url('directory/', config)}
"""
    write(ROOT / "llms.txt", llms)


def prune() -> int:
    """Delete generated pages whose meeting is no longer published."""
    removed = 0
    for top in ("meetings", "years", "topics", "resolutions", "book", "directory", "kora", "budget"):
        for path in sorted((ROOT / top).rglob("*")):
            if path.is_file() and path.name in ("index.html", "event.ics") and rel_posix(path) not in OUTPUTS:
                path.unlink()
                removed += 1
                if not any(path.parent.iterdir()):
                    path.parent.rmdir()
    for path in (ROOT / "data" / "meeting-archive").glob("*.json"):
        if rel_posix(path) not in OUTPUTS:
            path.unlink()
            removed += 1
    return removed


def published_meetings() -> list[dict]:
    bundle = load_meetings()
    validate(bundle)
    meetings = [m for m in bundle.get("meetings") or [] if is_published(m, today_local())]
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
    held = held_archive_meetings(meetings)
    indexes = build_indexes(held, today=TODAY)
    for m in meetings:
        build_meeting_page(m, config)
    years = sorted({m["date"][:4] for m in held}, reverse=True)
    build_meeting_archive(held, config, years)
    upcoming = scheduled_meetings(meetings, config)
    build_index(held, upcoming, config, years)
    build_topic_pages(meetings, config, indexes)
    build_resolutions_page(meetings, config, indexes)
    build_schedule(meetings, upcoming, config, schedule)
    build_about(config)
    build_year_pages(meetings, config)
    BOOK_PAGES[:] = [p for p in build_book(held, config, TODAY, indexes, write, html_page)
                     if p not in ("book/index.html", "book/all/index.html")]
    build_directory(config, write, html_page)
    build_kora(config, write, html_page)
    build_project_records(config, write)
    BUDGET_PAGES[:] = build_budget(config, write, html_page)
    BUDGET_PAGES.append(build_property_tax(config, meetings, TODAY, write, html_page))
    BUDGET_PAGES.append(build_projects(config, write, html_page))
    build_calendars(meetings, config)
    build_feed_and_sitemap(meetings, config)
    removed = prune()
    write(STATE_PATH, json.dumps(STATE, indent=1, sort_keys=True))
    buildstamp.write_manifest(buildstamp.inputs_hash(upcoming_ids(meetings)), OUTPUTS)
    buildstamp.finish()
    print(f"built {len(meetings)} meeting pages; {len(CHANGED)} files changed, {removed} removed")


if __name__ == "__main__":
    main()
