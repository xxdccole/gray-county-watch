#!/usr/bin/env python3
"""Sanity-check the generated site and calendars."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import buildstamp  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
errors = []


def need(rel: str) -> Path:
    path = ROOT / rel
    if not path.exists():
        errors.append(f"missing {rel}")
    return path


def check_ics() -> None:
    manifest = json.loads((ROOT / "data" / "meetings.json").read_text(encoding="utf-8"))["meetings"]
    from bocc_changes import validate
    validate({"meetings": manifest})
    by_uid = {f"{m['body']}-{m['date']}@xxdccole.github.io": m for m in manifest}
    for path in [*ROOT.glob("calendars/*.ics"), *ROOT.glob("meetings/**/event.ics")]:
        rel = path.relative_to(ROOT).as_posix()
        data = path.read_bytes()
        if b"\n" in data.replace(b"\r\n", b"") or b"\r\r" in data or not data.endswith(b"\r\n"):
            errors.append(f"{rel} does not use CRLF line endings throughout")
        if any(len(line) > 75 for line in data.split(b"\r\n")):
            errors.append(f"{rel} has an unfolded line over 75 octets")
        for ev in data.decode("utf-8").split("BEGIN:VEVENT")[1:]:
            uid = re.search(r"UID:(\S+)", ev).group(1)
            m = by_uid.get(uid)
            if m is None:
                errors.append(f"{rel}: {uid} is not in meetings.json")
                continue
            tentative = (m["body"] == "pz" and not m.get("confirmed") and not m.get("documents"))
            expected = "TENTATIVE" if tentative or m.get("status") == "unconfirmed" else "CONFIRMED"
            if m.get("status") in ("cancelled", "rescheduled"):
                expected = "CANCELLED"
            if f"STATUS:{expected}" not in ev.splitlines():
                errors.append(f"{rel}: {uid} has the wrong STATUS")
    for m in manifest:
        for doc in (m.get("documents") or {}).values():
            if doc.get("email_meta"):
                errors.append(f"{m['id']}: message details must not be published")


def check_build() -> None:
    """Fail if the build crashed or the site no longer matches its data."""
    try:
        from build import published_meetings, upcoming_ids
        errors.extend(buildstamp.problems(upcoming_ids(published_meetings())))
    except Exception as exc:  # noqa: BLE001
        errors.append(f"build code cannot run: {exc!r}")


def main() -> None:
    for rel in (
        "index.html",
        "meetings/index.html",
        "js/featured.js",
        "schedule/index.html",
        "about/index.html",
        "feed.xml",
        "css/style.css",
        "js/search.js",
        "calendars/bocc.ics",
        "calendars/pz.ics",
        "calendars/all.ics",
        "data/meetings.json",
        ".nojekyll",
        "favicon.ico",
        "img/og-default.jpg",
        "img/logo-96.jpg",
        "img/banner.jpg",
        "js/share.js",
        "topics/index.html",
        "resolutions/index.html",
        "budget/index.html",
        "budget/actions/index.html",
        "data/budget.json",
    ):
        need(rel)
    for rel in ("calendars/bocc.ics", "calendars/pz.ics", "calendars/all.ics"):
        path = ROOT / rel
        if not path.exists():
            continue
        raw = path.read_bytes().decode("utf-8")
        for token in ("BEGIN:VCALENDAR", "BEGIN:VTIMEZONE", "TZID:America/Chicago", "BEGIN:VEVENT", "UID:"):
            if token not in raw:
                errors.append(f"{rel} missing {token}")
    check_ics()
    check_build()
    import check_summaries as _fidelity
    _meetings = json.loads((ROOT / "data" / "meetings.json").read_text(encoding="utf-8"))["meetings"]
    for miss in _fidelity.check(_meetings, _fidelity.load_allowlist())["misses"]:
        errors.append(f"{miss['meeting']} [{miss['surface']}] states {miss['stated']!r}, not in its source: run scripts/check_summaries.py")
    import budget as _budget  # noqa: E402
    _budget_data, _ = _budget.extract()
    _budget_path = ROOT / "data" / "budget.json"
    if _budget_path.exists() and _budget_path.read_bytes() != _budget.dump(_budget_data):
        errors.append("data/budget.json does not match the minutes and budget text: run scripts/budget.py, then build.py")
    _budget_page = (ROOT / "budget" / "index.html").read_text(encoding="utf-8") if (ROOT / "budget" / "index.html").exists() else ""
    if re.search(r"<details\b[^>]*\sopen\b", _budget_page):
        errors.append("budget details must start collapsed")
    for year, budget in _budget_data["budgets"].items():
        if budget.get("published") and f'<details class="adopted-year" id="budget-{year}">' not in _budget_page:
            errors.append(f"missing collapsible {year} budget")
    benefits_path = need("budget/projects/index.html")
    benefits = benefits_path.read_text(encoding="utf-8") if benefits_path.is_file() else ""
    for token in ('id="benefit-filters"', 'id="project-data"', 'id="unassigned"', 'id="method"',
                  'css/project-benefits.css?v=', 'js/project-benefits.js?v='):
        if token not in benefits:
            errors.append(f"benefit tracker missing {token}")
    records = json.loads(need("data/project-benefits.json").read_text(encoding="utf-8"))
    for project in records["projects"]:
        if f'id="{project["id"]}"' not in benefits:
            errors.append(f'Missing project {project["id"]}')
        for claim in project["claims"]:
            if benefits.count(f'data-key="{claim["id"]}"') != 1:
                errors.append(f'Missing or duplicated claim {claim["id"]}')
    tax_path = need("budget/property-tax/index.html")
    tax = tax_path.read_text(encoding="utf-8") if tax_path.is_file() else ""
    if any("budget/projects/" not in page for page in (_budget_page, tax, (ROOT / "index.html").read_text(encoding="utf-8"))):
        errors.append("missing benefit tracker link from home, budget or property tax page")
    for token in ('id="tax-rates"', 'id="worksheet"', 'id="records"', 'id="meetings"',
                  'css/property-tax.css?v=', 'js/property-tax.js?v='):
        if token not in tax:
            errors.append(f"property tax page missing {token}")
    if "budget/property-tax/" not in _budget_page or "budget/property-tax/" not in (ROOT / "index.html").read_text(encoding="utf-8"):
        errors.append("missing property tax link from the home page or budget tracker")
    for token in ("Adopted budget by fund", "Payments approved in minutes", "payroll not included"):
        if token not in _budget_page:
            errors.append(f"budget page missing '{token}'")
    sched = (ROOT / "schedule" / "index.html").read_text(encoding="utf-8") if (ROOT / "schedule" / "index.html").exists() else ""
    for token in ("calendars/bocc.ics", "calendars/pz.ics", "calendars/all.ics", "Add to calendar", "Get on the agenda email list", "arogers@grayco.org"):
        if token not in sched and token != "arogers@grayco.org":
            # mailto is urlencoded; address may only appear on about
            if token not in sched:
                errors.append(f"schedule page missing {token}")
    about = (ROOT / "about" / "index.html").read_text(encoding="utf-8") if (ROOT / "about" / "index.html").exists() else ""
    if "arogers@grayco.org" not in about and "arogers@grayco.org" not in sched:
        errors.append("clerk email not present on about or schedule")
    index = (ROOT / "index.html").read_text(encoding="utf-8") if (ROOT / "index.html").exists() else ""
    for token, where, blob in (
        ("og:image", "home page", index),
        ("img/og-default.jpg", "home page", index),
        ("61594586913880", "home page", index),
        ("Follow on Facebook", "home page", index),
        ("graycountywatch@protonmail.com", "about page", about),
        ("Kingman Accountability Project", "about page", about),
        ("The Limestone Post (Facebook)", "about page", about),
        ("61569175354213", "about page", about),
        ("61593694715891", "about page", about),
        ("61594586913880", "about page", about),
    ):
        if token not in blob:
            errors.append(f"{where} missing {token}")
    if "BALSTER" in index or "Llewellyn" in index:
        errors.append("home page must not publish the skipped easement-map graphic")

    archive_path = ROOT / "meetings/index.html"
    archive = archive_path.read_text(encoding="utf-8") if archive_path.exists() else ""
    for token in ('id="featured"', 'data-rotate', 'js/featured.js?v=', 'id="county-budget"', 'id="second-bid"',
                  'data-active><h2>Upcoming meetings</h2>', 'schedule/">View the full schedule',
                  'meetings/">Meetings</a>', 'budget/">Budget</a>'):
        if token not in index:
            errors.append(f"home page missing {token}")
    if any(token in index for token in ("data-meeting-row", "data-archive-table", "js/search.js", 'class="tree wide"')):
        errors.append("home page must not embed the meeting archive or budget tree")
    if 'data-filter-period' not in archive or 'js/search.js?v=' not in archive:
        errors.append("meeting archive missing filters or search script")

    # The archive must not include future dates. Keep the indexes on the home page.
    import re as _re
    from datetime import date as _date
    import sys as _sys
    from pathlib import Path as _P
    _sys.path.insert(0, str(_P(__file__).resolve().parent))
    from common import today_local as _today_local  # noqa: E402
    today = _today_local().isoformat()
    table_dates = _re.findall(r"<tr data-meeting-row[^>]*>\s*<td>(\d{4}-\d{2}-\d{2})</td>", archive)
    if not table_dates:
        errors.append("meeting archive has no meeting rows")
    future = [d for d in table_dates if d > today]
    if future:
        errors.append(f"meeting archive includes future dates {future[:5]}")
    # Enforce lazy archive partitioning at publication, not just in tests.
    from build import archive_quarter, held_archive_meetings, published_meetings
    expected = {}
    for m in held_archive_meetings(published_meetings()):
        expected.setdefault(archive_quarter(m["date"]), []).append(m["date"])
    if expected:
        latest = max(expected)
        if table_dates != expected[latest] or f'data-default-period="{latest}"' not in archive:
            errors.append("meeting archive must contain only the newest populated quarter")
        archive_dir = ROOT / "data" / "meeting-archive"
        expected_periods = dict(expected)
        expected_periods["all"] = [d for key in sorted(expected, reverse=True) for d in expected[key]]
        if {p.stem for p in archive_dir.glob("*.json")} != set(expected_periods):
            errors.append("quarter archive file set does not match the published meetings")
        for key, dates in expected_periods.items():
            path = archive_dir / f"{key}.json"
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
                actual = _re.findall(r"<tr data-meeting-row[^>]*>\s*<td>(\d{4}-\d{2}-\d{2})</td>", payload["rows"])
                if payload["period"] != key or actual != dates:
                    errors.append(f"{key}: archive rows do not match published meetings")
                if f"data/meeting-archive/{key}.json?v=" not in archive:
                    errors.append(f"{key}: missing versioned archive filter option")
            except (OSError, ValueError, KeyError, TypeError) as exc:
                errors.append(f"{key}: invalid archive payload: {exc}")
    if "id=\"indexes\"" not in index and "id='indexes'" not in index:
        errors.append("home page missing pinned Index block")
    if "topics/" not in index or "resolutions/" not in index:
        errors.append("home Index pin missing topic or resolutions link")
    topics = (ROOT / "topics/index.html").read_text(encoding="utf-8") if (ROOT / "topics/index.html").exists() else ""
    resolutions = (ROOT / "resolutions/index.html").read_text(encoding="utf-8") if (ROOT / "resolutions/index.html").exists() else ""
    if "Invenergy" not in topics and "wind-energy" not in topics:
        errors.append("topic index missing wind/energy entries")
    if "Resolution" not in resolutions:
        errors.append("resolutions index missing Resolution entries")
    # The Minutes Book: front page with a TOC, yearly chapters, no future meetings.
    for rel in ("book/index.html", "book/all/index.html", f"book/{today[:4]}/index.html", "book/gray-county-minutes-book.pdf"):
        need(rel)
    book_front = (ROOT / "book/index.html").read_text(encoding="utf-8") if (ROOT / "book/index.html").exists() else ""
    for token in ("Table of contents", "Machine-drafted", "toc-meetings", "gray-county-minutes-book.pdf"):
        if token not in book_front:
            errors.append(f"book front page missing {token}")
    if "book/" not in index or ">Book<" not in index:
        errors.append("home page missing Book nav link or Index card")
    for path in (ROOT / "book").glob("*/index.html"):
        page = path.read_text(encoding="utf-8")
        later = [d for d in _re.findall(r'id="m-(\d{4}-\d{2}-\d{2})"', page) if d > today]
        if later:
            errors.append(f"{path.relative_to(ROOT).as_posix()} includes future meetings {later[:3]}")
        if "BALSTER" in page or "Llewellyn" in page:
            errors.append(f"{path.relative_to(ROOT).as_posix()} must not publish the skipped easement-map names")
    # Sidebar (related pages), county directory and the KORA request generator.
    for rel, page in (("home page", index), ("about page", about)):
        side = page[page.find('<aside class="sidebar"'):]
        for token in ("Related pages", "Kingman Accountability Project", "The Limestone Post", "61569175354213",
                      "61593694715891", "61594586913880", "kora/", "directory/", "book/", "schedule/"):
            if token not in side:
                errors.append(f"{rel} sidebar missing {token}")
    for rel in ("directory/index.html", "kora/index.html", "js/kora.js"):
        need(rel)
    directory = (ROOT / "directory/index.html").read_text(encoding="utf-8") if (ROOT / "directory/index.html").exists() else ""
    kora = (ROOT / "kora/index.html").read_text(encoding="utf-8") if (ROOT / "kora/index.html").exists() else ""
    kora_js = (ROOT / "js/kora.js").read_text(encoding="utf-8") if (ROOT / "js/kora.js").exists() else ""
    for token in ("arogers@grayco.org", "Freedom of Information Officer", "Last verified", "Verified", "KORA requests"):
        if token not in directory:
            errors.append(f"directory missing {token}")
    for token in ("What is KORA?", "How a request is put together", "Not legal advice", "45-218", "45-215",
                  "Nothing you type is stored or sent", "kora-data", "js/kora.js"):
        if token not in kora:
            errors.append(f"kora page missing {token}")
    for token in ("45-215 et seq.", "45-218(d)", "third business day", "45-219", "45-221(d)", "specific provision of law",
                  "electronic", "encodeURIComponent", "mailto:", ".txt"):
        if token not in kora_js and token not in kora:
            errors.append(f"kora generator missing {token}")
    for rel, page in (("directory", directory), ("kora", kora), ("kora.js", kora_js)):
        low = page.lower()
        for bad in ("mgiardine", "gmail.com", "chrisc@", "7802 z", "thresher", "invenergy", "parcel id"):
            if bad in low:
                errors.append(f"{rel} must not publish {bad!r}")
    if "fetch(" in kora_js or "XMLHttpRequest" in kora_js or "localStorage" in kora_js:
        errors.append("kora.js must stay client-side: no network calls or storage")
    for token in ("kora/", "directory/"):
        if token not in index[:index.find("</nav>")] or token not in index[index.find('id="indexes"'):]:
            errors.append(f"home page missing {token} in nav or Index")
    css = (ROOT / "css/style.css").read_text(encoding="utf-8") if (ROOT / "css/style.css").exists() else ""
    if "max-height: 360px" in css and "hero-media" in css[css.find("hero-media"):css.find("hero-media")+200]:
        errors.append("hero banner still uses a max-height crop")
    if "aspect-ratio: 2033 / 774" not in css and "aspect-ratio:2033/774" not in css.replace(" ", ""):
        errors.append("hero banner missing cover aspect-ratio")
    # Static assets carry a content-hash query so browsers pick up new CSS/JS right away.
    import hashlib as _hl
    for asset in ("css/style.css", "js/share.js"):
        ver = _hl.sha256((ROOT / asset).read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:10]
        for rel, page in (("home page", index), ("about page", about)):
            if f"{asset}?v={ver}" not in page:
                errors.append(f"{rel} does not link {asset}?v={ver} (stale or unversioned asset link)")
    if "kora.js?v=" not in kora:
        errors.append("kora page links js/kora.js without a version query")
    strip = index[index.find('class="related-strip"'):]
    if 'class="related-strip"' not in index or index.find('class="related-strip"') > index.find('id="indexes"') \
            or "61569175354213" not in strip[:1500] or "61593694715891" not in strip[:1500]:
        errors.append("home page missing the Related pages strip just above the pinned Index")
    if "max-width: 760px" not in css or "related-strip" not in css:
        errors.append("css missing the 760px sidebar breakpoint or related strip styles")
    if errors:
        print("FAIL")
        for e in errors[:25]:
            print(" -", e)
        raise SystemExit(1)
    print("ok")


if __name__ == "__main__":
    main()
