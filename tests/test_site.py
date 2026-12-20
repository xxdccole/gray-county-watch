"""Offline tests. Each test works on a throwaway copy of the project; no network, no browser."""
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
# A minimal but valid one-page PDF builder, so tests need no real county files.
PARTS = ("data", "scripts", "summaries", "text", "meetings", "years", "calendars", "schedule", "about", "inbox", "css", "js", "img", "book", "projects")
FILES = ("index.html", "feed.xml", "sitemap.xml", "llms.txt", ".nojekyll", ".gitattributes", "favicon.ico")


def make_pdf(text="hello", author=None):
    import io
    from pypdf import PdfWriter
    w = PdfWriter()
    w.add_blank_page(200, 200)
    w.metadata = {"/Title": text, **({"/Author": author} if author else {})}
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()



def make_text_pdf(text):
    """A one-page PDF whose visible text pdftotext can read."""
    content = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("latin-1", "replace")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>stream\n" % len(content) + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + obj + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n" % (len(objects) + 1)
    out += b"0000000000 65535 f \n"
    for off in offsets:
        out += b"%010d 00000 n \n" % off
    out += b"trailer<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


@pytest.fixture
def site(tmp_path):
    root = tmp_path / "site"
    for name in PARTS:
        shutil.copytree(REPO / name, root / name, ignore=shutil.ignore_patterns("__pycache__"))
    # Reconciliation now validates the original PDFs. Copy only the source
    # documents, leaving generated site artifacts out of this fixture.
    shutil.copytree(REPO / "docs", root / "docs")
    for name in FILES:
        shutil.copy2(REPO / name, root / name)
    assert run(root, "build.py").returncode == 0  # normalize to today's date
    return root


def run(root, script, *args, **kw):
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8", **kw.pop("env", {})}
    return subprocess.run([sys.executable, str(root / "scripts" / script), *args], capture_output=True, text=True,
                          encoding="utf-8", env=env, **kw)


def py(root, code):
    r = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(root / 'scripts')!r})\n{code}"],
                       capture_output=True, text=True, encoding="utf-8",
                       env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8"})
    assert r.returncode == 0, r.stderr
    return r.stdout


def load(root):
    return json.loads((root / "data/meetings.json").read_text(encoding="utf-8"))


def save(root, bundle):
    (root / "data/meetings.json").write_bytes((json.dumps(bundle, indent=2, ensure_ascii=False) + "\n").encode())


def get(bundle, mid):
    return next(m for m in bundle["meetings"] if m["id"] == mid)


def snapshot(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


# ---- build determinism and stale/crash detection

def test_rebuild_changes_nothing(site):
    before = snapshot(site)
    assert run(site, "build.py").returncode == 0
    assert snapshot(site) == before
    assert run(site, "check_site.py").returncode == 0


def test_check_fails_when_data_changed_without_build(site):
    b = load(site)
    get(b, "bocc-2026-12-15")["time"] = "13:00"
    save(site, b)
    r = run(site, "check_site.py")
    assert r.returncode != 0 and "stale" in r.stdout


def test_check_fails_when_output_edited(site):
    p = site / "index.html"
    p.write_bytes(p.read_bytes() + b"x")
    assert run(site, "check_site.py").returncode != 0


@pytest.mark.parametrize("broken", ["def main(:", "import does_not_exist"])
def test_check_fails_after_build_crash(site, broken):
    p = site / "scripts/common.py"
    p.write_text(p.read_text(encoding="utf-8") + f"\n{broken}\n", encoding="utf-8")
    assert run(site, "build.py").returncode != 0
    assert run(site, "check_site.py").returncode != 0


def test_crash_is_detected_even_if_code_is_restored(site):
    p = site / "scripts/common.py"
    good = p.read_bytes()
    p.write_bytes(good + b"\nimport does_not_exist\n")
    assert run(site, "build.py").returncode != 0
    p.write_bytes(good)
    r = run(site, "check_site.py")
    assert r.returncode != 0 and "did not finish" in r.stdout


def test_one_change_touches_only_related_files(site):
    before = snapshot(site)
    b = load(site)
    get(b, "bocc-2020-01-15")["summary"]["short"] = "Edited."
    save(site, b)
    assert run(site, "build.py").returncode == 0
    changed = {k for k, v in snapshot(site).items() if before.get(k) != v}
    assert {"meetings/2020-01-15/index.html", "feed.xml"} - changed <= {"feed.xml"}
    # The archive embeds the edited quarter and all-meetings cache keys.
    # Verify both change and reject any unrelated index modifications.
    archive = "meetings/index.html"
    quarter = "data/meeting-archive/2020-Q1.json"
    assert {archive, quarter, "data/meeting-archive/all.json"} <= changed
    pattern = rb"(data/meeting-archive/(?:2020-Q1|all)\.json\?v=)[0-9a-f]{10}"
    assert re.sub(pattern, rb"\1", before[archive]) == re.sub(pattern, rb"\1", (site / archive).read_bytes())
    assert not [c for c in changed if c.startswith("meetings/") and c != archive and "2020-01-15" not in c]
    assert not [c for c in changed if c.startswith("projects/") or c == "data/project-records.json"]


# ---- calendars

def test_ics_is_crlf_folded_and_stable_uid(site):
    data = (site / "calendars/all.ics").read_bytes()
    assert b"\n" not in data.replace(b"\r\n", b"") and b"\r\r" not in data
    assert all(len(line) <= 75 for line in data.split(b"\r\n"))
    text = data.decode()
    assert "UID:bocc-2026-11-30@xxdccole.github.io" in text
    assert "BEGIN:VTIMEZONE" in text and "TZID:America/Chicago" in text


def test_lf_only_ics_fails_check(site):
    p = site / "calendars/all.ics"
    p.write_bytes(p.read_bytes().replace(b"\r\n", b"\n"))
    r = run(site, "check_site.py")
    assert r.returncode != 0 and "CRLF" in r.stdout


def test_gitattributes_never_converts_ics(site):
    assert re.search(r"^\*\.ics -text$", (site / ".gitattributes").read_text(), re.M)


# ---- planning & zoning

def test_pz_is_tentative_and_no_past_generated_dates(site):
    today = date.today().isoformat()
    pz = [m for m in load(site)["meetings"] if m["body"] == "pz"]
    assert pz
    text = (site / "calendars/pz.ics").read_text(encoding="utf-8")
    events = text.split("BEGIN:VEVENT")[1:]
    assert events and all("STATUS:TENTATIVE" in e and "SUMMARY:Tentative: " in e for e in events)
    assert all(re.search(r"DTSTART[^:]*:(\d{8})", e).group(1) >= today.replace("-", "") for e in events)
    nxt = min(m["date"] for m in pz if m["date"] >= today)
    assert 'class="tentative"' in (site / f"meetings/pz/{nxt}/index.html").read_text(encoding="utf-8")


def test_pz_rule_comes_from_config(site):
    p = site / "data/site-config.json"
    cfg = json.loads(p.read_text(encoding="utf-8"))
    cfg["pz"].update(weekday="Thursday", nth=3, time="19:30")
    p.write_text(json.dumps(cfg), encoding="utf-8")
    assert run(site, "refresh_pz.py").returncode == 0
    up = [m for m in load(site)["meetings"] if m["body"] == "pz"]
    assert up and all(date.fromisoformat(m["date"]).weekday() == 3 and m["time"] == "19:30" for m in up)
    assert all(15 <= date.fromisoformat(m["date"]).day <= 21 for m in up)


def test_confirming_pz_clears_tentative_and_bumps_sequence(site):
    day = min(m["date"] for m in load(site)["meetings"] if m["body"] == "pz" and m["date"] >= date.today().isoformat())
    assert run(site, "refresh_pz.py", "--confirm", day).returncode != 0  # needs a source
    assert run(site, "refresh_pz.py", "--confirm", day, "--source", "https://www.grayco.org/x").returncode == 0
    assert get(load(site), f"pz-{day}")["sequence"] == 1
    assert run(site, "build.py").returncode == 0
    ev = (site / f"meetings/pz/{day}/event.ics").read_text(encoding="utf-8")
    assert "STATUS:CONFIRMED" in ev and "SEQUENCE:1" in ev and "Tentative" not in ev
    assert run(site, "check_site.py").returncode == 0


def test_scraper_has_no_hardcoded_pz_rule():
    src = (REPO / "scripts/scrape.py").read_text(encoding="utf-8")
    assert "weekday=2" not in src and '"18:00"' not in src and '"Wednesday"' not in src


# ---- feed

def test_feed_is_newest_held_first_and_stable(site):
    feed = (site / "feed.xml").read_text(encoding="utf-8")
    days = re.findall(r"<entry>.*?— (\d{4}-\d{2}-\d{2})</title>", feed, re.S)
    today = date.today().isoformat()
    held = [d for d in days if d < today]
    assert held and days[: len(held)] == sorted(held, reverse=True)
    assert len(set(re.findall(r"<updated>(.*?)</updated>", feed))) > 1


# ---- inbox, versioning, privacy

def test_replacement_is_archived_before_overwrite(site):
    day = "2026-12-15"
    first, second, third = make_pdf("one"), make_pdf("two"), make_pdf("three")
    for body in (first, second, third, third):
        (site / f"inbox/incoming/{day}-agenda.pdf").write_bytes(body)
        r = run(site, "ingest_inbox.py")
        assert r.returncode == 0, r.stderr
    folder = site / "docs/2026" / day
    assert (folder / "agenda.pdf").read_bytes() == third
    assert (folder / "agenda-v1.pdf").read_bytes() == first
    assert (folder / "agenda-v2.pdf").read_bytes() == second
    doc = get(load(site), f"bocc-{day}")["documents"]["agenda"]
    assert [v["path"] for v in doc["versions"]] == [f"docs/2026/{day}/agenda-v{n}.pdf" for n in (1, 2)]
    assert get(load(site), f"bocc-{day}")["sequence"] == 3


def test_docx_replacement_archives_old_pdf_and_drops_author(site):
    out = py(site, f"""
import ingest_inbox as ii, common, io
from pathlib import Path
from pypdf import PdfReader, PdfWriter
def fake(src, dest):
    w = PdfWriter(); w.add_blank_page(200, 200)
    w.metadata = {{"/Author": "A Person", "/Title": src.read_bytes().decode()}}
    dest.parent.mkdir(parents=True, exist_ok=True)
    b = io.BytesIO(); w.write(b); dest.write_bytes(b.getvalue()); return dest
ii.convert_docx_to_pdf = fake
day = "2026-12-15"
for body in (b"v-one", b"v-two", b"v-two"):
    (ii.INCOMING / f"{{day}}-agenda.docx").write_bytes(body)
    assert ii.main() == 0
d = common.DOCS / "2026" / day
print(sorted(p.name for p in d.iterdir()))
print(PdfReader(d / "agenda-v1.pdf").metadata.title, PdfReader(d / "agenda.pdf").metadata.title)
print(any(b"A Person" in p.read_bytes() for p in d.iterdir()))
""")
    assert "['agenda-v1.pdf', 'agenda.pdf']" in out
    assert "v-one v-two" in out and out.strip().endswith("False")


def test_ingest_publishes_no_message_details_and_rejects_html(site):
    inc = site / "inbox/incoming"
    (inc / "2026-12-15-agenda.pdf").write_bytes(make_pdf())
    (inc / "2026-12-15-agenda.meta.json").write_text(json.dumps(
        {"from": "someone@example.org", "subject": "secret subject", "source_url": "https://mail.example.org/1"}))
    (inc / "2026-12-31-agenda.pdf").write_bytes(b"<html>pdf viewer stub</html>")
    assert run(site, "ingest_inbox.py").returncode == 1
    raw = (site / "data/meetings.json").read_text(encoding="utf-8")
    assert "someone@example.org" not in raw and "secret subject" not in raw and "mail.example.org" not in raw
    assert not (site / "docs/2026/2026-12-31").exists()


# ---- summaries

def test_nov_16_public_comment_time():
    text = (REPO / "summaries/2026/2026-11-16.md").read_text(encoding="utf-8")
    m = get(load(REPO), "bocc-2026-11-16")
    if "minutes" not in m["documents"]:
        assert "9:00–9:15 a.m." in text and "9:15 a.m. Public" not in text


def test_summary_regenerates_only_when_sources_change(site):
    before = snapshot(site / "summaries")
    assert "wrote=0" in run(site, "summarize.py").stdout
    b = load(site)
    m = get(b, "bocc-2026-11-16")
    (site / "text/2026/2026-11-16/minutes.txt").write_text(
        "The Gray County Board of Commissioners met in regular session on Monday, November 16, 2026, at 9:00 a.m.\n",
        encoding="utf-8")
    m["documents"]["minutes"] = {"sha256": "f" * 64, "text_path": "text/2026/2026-11-16/minutes.txt",
                                 "path": "docs/2026/2026-11-16/minutes.pdf", "imported_at": "2026-12-01T09:00:00-06:00"}
    save(site, b)
    assert "wrote=1" in run(site, "summarize.py").stdout
    assert "met in regular session" in get(load(site), "bocc-2026-11-16")["summary"]["short"]
    after = snapshot(site / "summaries")
    assert {k for k in after if before.get(k) != after[k]} == {"2026/2026-11-16.md"}


def test_edited_summary_is_kept_before_regeneration(site):
    p = site / "summaries/2026/2026-11-16.md"
    p.write_text("hand written\n", encoding="utf-8")
    b = load(site)
    get(b, "bocc-2026-11-16")["documents"]["agenda"]["sha256"] = "0" * 64
    save(site, b)
    assert run(site, "summarize.py").returncode == 0
    assert (p.parent / "2026-11-16-v1.md").read_text(encoding="utf-8") == "hand written\n"
    assert "hand written" not in p.read_text(encoding="utf-8")


def test_mailto_href(site):
    html = (site / "about/index.html").read_text(encoding="utf-8")
    assert ("mailto:arogers@grayco.org?subject=Please%20add%20me%20to%20the%20Board%20of%20County%20Commissioners"
            "%20agenda%20email%20list&amp;body=Hello%20Ms.%20Rogers%2C%0A%0A") in html

def test_ingest_sidecar_aliases_and_pdf_text_date(site):
    inc = site / "inbox/incoming"
    # Sidecar aliases, filename has no date.
    (inc / "packet.pdf").write_bytes(make_pdf("packet"))
    (inc / "packet.meta.json").write_text(json.dumps(
        {"meeting_date": "2026-12-15", "doc_type": "packet", "from": "secret@example.org"}))
    assert run(site, "ingest_inbox.py").returncode == 0
    raw = (site / "data/meetings.json").read_text(encoding="utf-8")
    assert "secret@example.org" not in raw
    assert (site / "docs/2026/2026-12-15/packet.pdf").exists()

    # Date taken from the printed agenda when filename and sidecar have none.
    (inc / "agenda.pdf").write_bytes(make_text_pdf("DATE: Monday, November 16, 2026"))
    r = run(site, "ingest_inbox.py")
    assert r.returncode == 0, r.stderr
    assert (site / "docs/2026/2026-11-16/agenda.pdf").exists()

    # Ambiguous dates that match more than one known meeting should fail.
    (inc / "notes.pdf").write_bytes(make_text_pdf("November 16, 2026 and December 15, 2026"))
    assert run(site, "ingest_inbox.py").returncode == 1
    assert (inc / "notes.pdf").exists()


def test_update_site_runs_full_chain(site):
    r = run(site, "update_site.py")
    assert r.returncode == 0, r.stderr + r.stdout
    assert run(site, "check_site.py").returncode == 0


def test_rebuild_workflow_is_scheduled_and_does_not_scrape():
    text = (REPO / ".github/workflows/daily.yml").read_text(encoding="utf-8")
    assert "python scripts/scrape.py" not in text
    assert "cron:" in text
    assert "update_site.py" in text
    assert "never contacts grayco.org" in text or "never contact" in text


def test_social_links_and_og_image(site):
    home = (site / "index.html").read_text(encoding="utf-8")
    about = (site / "about/index.html").read_text(encoding="utf-8")
    meeting = (site / "meetings/2026-10-30/index.html").read_text(encoding="utf-8")
    footer = home.split("<footer>", 1)[1]
    assert 'property="og:image"' in home and "img/og-default.jpg" in home
    assert 'name="twitter:card" content="summary_large_image"' in home
    assert "rel=\"me\"" in home and "61594586913880" in home
    assert "Follow on Facebook" in home
    # Primary follow CTA is the Watch page, not a related page
    assert home.count("61594586913880") >= 1
    header = home.split("</header>", 1)[0]
    assert "61569175354213" not in header and "61593694715891" not in header
    # Related pages live in the sidebar on every page
    sidebar = home.split('<aside class="sidebar"', 1)[1].split("</aside>", 1)[0]
    assert "Related pages" in sidebar and "61569175354213" in sidebar and "61593694715891" in sidebar
    assert "Follow on Facebook" in sidebar and "kora/" in sidebar and "directory/" in sidebar
    assert '<aside class="sidebar"' in meeting
    assert "rel=\"me\"" not in footer.split("Related", 1)[1]
    assert "Kingman Accountability Project" in about and "Kingman Accountability Project" in footer
    assert "The Limestone Post (Facebook)" in about and "The Limestone Post (Facebook)" in footer
    assert "61569175354213" in about and "61593694715891" in about
    assert "graycountywatch@protonmail.com" in about
    assert "People, Land, Facts, Accountability" in home
    assert "from-facebook/post-who-we-inherit" in home
    registry = 'href="https://gray-county-road-register.github.io/GRRR/"'
    assert all(registry in part for part in (sidebar, footer, meeting, about))
    assert registry in home.split('class="related-strip"', 1)[1].split("</div>", 1)[0]
    posts = json.loads((site / "data/site-config.json").read_text(encoding="utf-8"))["facebookPosts"]
    assert home.count('class="fb-update"') == min(4, len(posts))
    assert posts[0]["url"].replace("&", "&amp;") in home
    assert "BALSTER" not in home and "Llewellyn" not in home
    assert "sharer/sharer.php" in meeting and "twitter.com/intent/tweet" in meeting
    assert "data-copy-link" in meeting and "js/share.js" in meeting
    assert "Follow on Facebook" in meeting
    # Renaming a related label in config is enough to change the About/footer text
    cfg_path = site / "data/site-config.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    cfg["related"][0]["label"] = "Renamed Related Page"
    cfg_path.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    assert run(site, "build.py").returncode == 0
    about2 = (site / "about/index.html").read_text(encoding="utf-8")
    assert "Renamed Related Page" in about2 and "Kingman Accountability Project" not in about2


def test_minutes_listing_hides_future_and_pins_index(site):
    from datetime import date as _date
    import sys
    sys.path.insert(0, str(site / "scripts"))
    from common import today_local
    today = today_local().isoformat()
    home = (site / "index.html").read_text(encoding="utf-8")
    listing = (site / "meetings/index.html").read_text(encoding="utf-8")
    for page in (home, listing, (site / "about/index.html").read_text(encoding="utf-8")):
        assert 'meetings/">Meetings</a>' in page and '/">Home</a>' in page
    assert "data-meeting-row" not in home and "data-filter-period" not in home
    assert 'id="featured"' in home and home.count("data-panel") == home.count("data-pick") == 5
    assert 'data-active><h2>Upcoming meetings</h2>' in home and 'schedule/">View the full schedule' in home
    assert "js/featured.js?v=" in home and "js/search.js" not in home
    assert "js/search.js?v=" in listing and "js/featured.js" not in listing
    assert 'id="second-bid"' in home and 'id="county-budget"' in home
    assert "years/2026/" in listing and 'meetings/</loc>' in (site / "sitemap.xml").read_text(encoding="utf-8")
    years_2027 = site / "years/2027/index.html"
    dates = re.findall(r"<tr data-meeting-row[^>]*>\s*<td>(\d{4}-\d{2}-\d{2})</td>", listing)
    assert dates, "expected meeting rows in the archive"
    assert all(d <= today for d in dates)
    assert "2026-11-30" not in dates if today < "2026-11-30" else True
    assert 'id="indexes"' in home
    assert "Open the topic index" in home and "Open the resolutions index" in home
    assert "Held meetings through" in listing
    topics = (site / "topics/index.html").read_text(encoding="utf-8")
    resolutions = (site / "resolutions/index.html").read_text(encoding="utf-8")
    assert "Invenergy" in topics or "wind-energy" in topics
    assert "id=\"wind-energy\"" in topics or 'id="wind-energy"' in topics
    assert "meetings/2026-10-30" in topics
    assert "Resolution" in resolutions and "2023-03" in resolutions
    # Year pages also hide future dates
    y2026 = (site / "years/2026/index.html").read_text(encoding="utf-8")
    ydates = re.findall(r"<td>(\d{4}-\d{2}-\d{2})</td>", y2026)
    assert ydates and all(d <= today for d in ydates)
    if today < "2027-01-01":
        assert not years_2027.exists()


def test_upcoming_preview_uses_active_dates_and_agendas():
    sys.path.insert(0, str(REPO / "scripts"))
    import build
    config = build.load_config()
    day = build.TODAY
    morning = {"body": "bocc", "date": day, "time": "09:15", "status": "scheduled",
               "documents": {"agenda": {"path": "docs/current/agenda.pdf"},
                             "packet": {"path": "docs/current/packet.pdf"}}}
    evening = {"body": "pz", "date": day, "time": "18:00", "status": "tentative"}
    excluded = [dict(morning, status=s) for s in ("cancelled", "rescheduled", "unconfirmed", "held")]
    later = dict(morning, date="2099-08-01")
    rows = build.scheduled_meetings([later, evening, *excluded, dict(morning, date="2018-01-01"), morning], config)
    assert rows == [morning, evening, later]
    preview = build.upcoming_preview(rows, config)
    assert preview.count("<time ") == 2 and preview.index("9:15 AM CT") < preview.index("6:00 PM CT")
    assert "2099-08-01" not in preview and preview.count("Tentative") == 1
    assert 'docs/current/agenda.pdf"' in preview and 'packet.pdf' not in preview
    assert preview.count("No agenda on file") == 1
    packet = dict(morning, documents={"packet": {"path": "docs/current/packet.pdf"}})
    assert 'docs/current/packet.pdf"' in build.upcoming_preview([packet], config)
    county = dict(morning, documents={"agenda": {"source_url": "https://www.grayco.org/media/123"}})
    assert 'href="https://www.grayco.org/media/123"' in build.upcoming_preview([county], config)
    assert "No upcoming meetings" in build.upcoming_preview([], config)


def test_meeting_archive_loads_latest_quarter_only(site):
    from collections import Counter

    listing = (site / "meetings/index.html").read_text(encoding="utf-8")
    expected = json.loads(py(site, """import json
from build import published_meetings, held_archive_meetings, archive_quarter
print(json.dumps([(archive_quarter(m["date"]), m["date"]) for m in held_archive_meetings(published_meetings())]))
"""))
    row_dates = lambda html: re.findall(r"<tr data-meeting-row[^>]*>\s*<td>(\d{4}-\d{2}-\d{2})</td>", html)
    periods = sorted({p for p, _ in expected}, reverse=True)
    latest = periods[0]
    assert f'data-default-period="{latest}"' in listing
    assert row_dates(listing) == [d for p, d in expected if p == latest]
    assert len(row_dates(listing)) < len(expected), "historical rows must not be embedded"
    archive = site / "data/meeting-archive"
    assert {p.stem for p in archive.glob("*.json")} == set(periods) | {"all"}
    for p in periods:
        payload = json.loads((archive / f"{p}.json").read_text(encoding="utf-8"))
        assert payload["period"] == p
        assert row_dates(payload["rows"]) == [d for k, d in expected if k == p]
        assert f'data/meeting-archive/{p}.json?v=' in listing
    all_payload = json.loads((archive / "all.json").read_text(encoding="utf-8"))
    assert all_payload["period"] == "all"
    assert Counter(row_dates(all_payload["rows"])) == Counter(d for _, d in expected)
    assert 'value="all"' in listing and 'All quarters (full archive)' in listing
    stale = archive / "1900-Q1.json"
    stale.write_text("{}", encoding="utf-8")
    assert run(site, "build.py").returncode == 0
    assert not stale.exists()


def test_hero_banner_shows_full_cover(site):
    css = (site / "css/style.css").read_text(encoding="utf-8")
    # The live crop was max-height + object-fit:cover; the full 2033x774 cover must show.
    hero = css[css.find(".hero-media"):css.find(".hero-media") + 400]
    assert "aspect-ratio: 2033 / 774" in hero or "aspect-ratio:2033/774" in hero.replace(" ", "")
    assert "max-height: 360px" not in hero
    assert "object-fit: contain" in hero or "object-fit:contain" in hero.replace(" ", "")


def test_summaries_are_complete_sentences():
    """Spot-check improved summaries, prioritizing 2023-2026."""
    path = REPO / "summaries/2023/2023-02-15.md"
    text = path.read_text(encoding="utf-8")
    assert "Manure Screw Press Building on a tract in the NW1/4" in text
    assert not text.split("## Actions recorded", 1)[1].splitlines()[2].endswith("on a tract in the")
    short_files = []
    for p in sorted((REPO / "summaries").glob("202[3-6]/*.md")):
        if p.name.endswith("-v1.md") or "-v" in p.stem:
            continue
        body = p.read_text(encoding="utf-8")
        # The short lede is the first paragraph after the heading
        paras = [ln.strip() for ln in body.splitlines() if ln.strip() and not ln.startswith("#") and not ln.startswith("_")]
        if not paras:
            short_files.append(p.name)
            continue
        lede = paras[0]
        assert not lede.endswith((" in the", " on a tract in the", " for a", " of the")), f"{p.name}: truncated lede: {lede[-80:]}"


def test_directory_and_kora(site):
    directory = (site / "directory/index.html").read_text(encoding="utf-8")
    kora = (site / "kora/index.html").read_text(encoding="utf-8")
    for email in ("arogers@grayco.org", "swendel@grayco.org", "rshriner@grayco.org",
                  "kschmidt@grayco.org", "mcastillo@grayco.org"):
        assert f'mailto:{email}' in directory and email in kora
    assert "mgiardine" not in directory + kora and "gmail.com" not in directory + kora
    assert "Last verified" in directory and "Freedom of Information Officer" in directory
    # the custodian is the default recipient
    assert '<option value="county-clerk" selected>' in kora
    assert "Not legal advice" in kora and "What is KORA?" in kora and "How a request is put together" in kora
    js = (site / "js/kora.js").read_text(encoding="utf-8")
    assert "encodeURIComponent" in js and "45-218(d)" in js and "fetch(" not in js
    home = (site / "index.html").read_text(encoding="utf-8")
    pin = home.split('id="indexes"', 1)[1]
    assert "kora/" in pin and "directory/" in pin


def test_asset_versions_and_related_strip(site):
    import hashlib
    home = (site / "index.html").read_text(encoding="utf-8")
    ver = hashlib.sha256((site / "css/style.css").read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:10]
    assert f"css/style.css?v={ver}" in home
    # changing the stylesheet changes the version on the next build
    with open(site / "css/style.css", "a", encoding="utf-8") as fh:
        fh.write("\n/* test */\n")
    assert run(site, "build.py").returncode == 0
    home2 = (site / "index.html").read_text(encoding="utf-8")
    assert f"css/style.css?v={ver}" not in home2 and "css/style.css?v=" in home2
    strip = home2.split('class="related-strip"', 1)[1].split("</div>", 1)[0]
    assert "61569175354213" in strip and "61593694715891" in strip and "Related pages" in strip
    assert home2.index('class="related-strip"') < home2.index('id="indexes"') < home2.index("<aside")
