#!/usr/bin/env python3
"""Daily check of grayco.org listings and Planning & Zoning page.

Uses Google Chrome (Playwright channel=chrome) when available, then Playwright
Chromium. In-page fetch() is required for /media/{id} PDFs because Cloudflare
blocks context.request and Chrome's PDF viewer intercepts navigations.

Exit codes (tools/gcw_intake.ps1 in cowork-logic reads these and the summary line):
  0 success. Re-checks of files already held may have failed (recheck_failed=N);
    the held files are unchanged and are checked again next run.
  1 with the "recent=... failed=N" summary line: partial. Everything that could be
    fetched is saved; N listed documents not held yet are retried next run.
  1 without a summary line: failure, nothing saved.
  2 CLOUDFLARE_BLOCKED (prints that token), nothing saved
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import json
import random
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bocc_changes import RETIRED, minutes_received, reconcile, validate
from common import (  # noqa: E402
    CACHE, DATA, ROOT, TZ, load_config, load_meetings, load_schedule, meeting_id, parse_hhmm,
    pz_schedule, refresh_pz, save_meetings, save_schedule, store_document,
    today_local, upsert_meeting,
)

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/WebKit/537.36"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
ORIGIN = "https://www.grayco.org"
CLOUDFLARE_TOKEN = "CLOUDFLARE_BLOCKED"
MONTHS = {m: i for i, m in enumerate(
    "January February March April May June July August September October November December".split(), 1)}
MONTHS.update({m[:3]: i for m, i in list(MONTHS.items())})
COL_TYPE = {
    "agendas": "agenda",
    "agenda": "agenda",
    "agenda packets": "packet",
    "packets": "packet",
    "minutes": "minutes",
    "video / audio": "video",
    "video": "video",
}


# Waits before the 2nd, 3rd and 4th try of one PDF (seconds, each +/- 50 %), and
# the most retries in one run, so a wholesale block cannot stretch it for long.
RETRY_WAITS = (2, 5, 10)
MAX_RETRIES = 30
# Pause after a document that failed: 2 s, then 4, 6 ... for failures in a row.
FAILURE_PAUSE, FAILURE_PAUSE_MAX = 2, 10
# Limit for one PDF request, headers and body, in milliseconds (as for a listing page).
FETCH_TIMEOUT = 60000


class CloudflareBlocked(Exception):
    pass


def is_challenge(title: str, html: str) -> bool:
    t = (title or "") + " " + (html or "")[:2000]
    return any(s in t for s in ("Just a moment", "Attention Required", "cf-challenge", "Enable JavaScript and cookies to continue"))


def parse_when(raw: str) -> tuple[str | None, str | None, str | None]:
    text = re.sub(r"\s+", " ", raw or "").strip()
    m = re.search(r"([A-Za-z]{3,9})\s+(\d{1,2}),\s+(20\d{2})(?:\s*\|\s*(.+))?", text)
    if not m:
        return None, None, None
    month = MONTHS.get(m.group(1)) or MONTHS.get(m.group(1)[:3].title())
    if not month:
        return None, None, None
    day = date(int(m.group(3)), month, int(m.group(2))).isoformat()
    clock = (m.group(4) or "").strip().lower().replace(" ", "")
    start = end = None
    if clock:
        parts = clock.split("-", 1)
        try:
            start = parse_hhmm(parts[0]).strftime("%H:%M")
        except Exception:
            start = None
        if len(parts) == 2:
            try:
                end = parse_hhmm(parts[1]).strftime("%H:%M")
            except Exception:
                end = None
    return day, start, end


def parse_listing(html: str, listing: str) -> list[dict]:
    soup = BeautifulSoup(html, "lxml")
    rows = []
    for tr in soup.select("table tbody tr"):
        date_cell = tr.select_one(".views-field-field-smart-date .tablesaw-cell-content") or tr.select_one(".views-field-field-smart-date")
        title_cell = tr.select_one(".views-field-title .tablesaw-cell-content") or tr.select_one(".views-field-title")
        view = tr.select_one(".views-field-view-node a[href]")
        if not date_cell:
            continue
        day, start, end = parse_when(date_cell.get_text(" ", strip=True))
        if not day:
            continue
        href = view["href"] if view else None
        if href and href.startswith("/"):
            href_path = href
            href_url = ORIGIN + href
        else:
            href_path = href
            href_url = href
        title = (title_cell.get_text(" ", strip=True) if title_cell else "County Commissioners Meeting")
        docs = []
        for td in tr.find_all("td"):
            label = ""
            strong = td.find("strong", class_="tablesaw-cell-label")
            if strong:
                label = strong.get_text(" ", strip=True).lower()
            dtype = COL_TYPE.get(label)
            if not dtype or dtype == "video":
                continue
            for a in td.find_all("a", href=True):
                href_a = a["href"]
                mid = None
                m = re.search(r"/media/(\d+)", href_a)
                if m:
                    mid = m.group(1)
                    source_url = ORIGIN + href_a if href_a.startswith("/") else href_a
                else:
                    continue
                docs.append({
                    "type": dtype,
                    "media_id": mid,
                    "source_url": source_url,
                    "title": (a.get("title") or "").strip(),
                    "original_filename": None,
                })
        rows.append({
            "date": day,
            "time": start,
            "end_time": end,
            "title": title,
            "source_path": href_path,
            "source_url": href_url,
            "documents": docs,
            "listing": listing,
        })
    return rows


def pager_pages(html: str, base: str) -> list[int]:
    pages = {0}
    for m in re.finditer(r"[?&]page=(\d+)", html):
        pages.add(int(m.group(1)))
    return sorted(pages)


def pz_rule_from_html(html: str, fallback: str) -> str:
    m = re.search(
        r"Planning and Zoning Committee will be holding their monthly meetings on the ((?:[ap]\.m\.|[^.<])+)",
        html,
        re.I,
    )
    if not m:
        return fallback
    sentence = "The Gray County Planning and Zoning Committee will be holding their monthly meetings on the " + m.group(1)
    return re.sub(r"\s+", " ", sentence).strip()


def fingerprint(rows: list[dict]) -> str:
    parts = []
    for row in rows:
        media = ",".join(sorted(d["media_id"] for d in row.get("documents") or []))
        parts.append(f"{row['date']}|{row.get('source_path')}|{media}|{row.get('time')}")
    raw = "\n".join(sorted(parts)).encode()
    return hashlib.sha256(raw).hexdigest()


async def open_browser():
    from playwright.async_api import async_playwright
    pw = await async_playwright().start()
    browser = None
    last = None
    for channel in ("chrome", None):
        try:
            kwargs = {"headless": True, "args": ["--no-sandbox", "--disable-gpu"]}
            if channel:
                kwargs["channel"] = channel
            browser = await pw.chromium.launch(**kwargs)
            break
        except Exception as exc:
            last = exc
            browser = None
    if browser is None:
        await pw.stop()
        raise RuntimeError(f"Could not launch a browser: {last}")
    context = await browser.new_context(user_agent=UA)
    page = await context.new_page()
    return pw, browser, context, page


async def goto(page, url: str) -> str:
    response = await page.goto(url, wait_until="domcontentloaded", timeout=60000)
    try:
        await page.wait_for_load_state("networkidle", timeout=15000)
    except Exception:
        pass
    html = await page.content()
    title = await page.title()
    if is_challenge(title, html):
        raise CloudflareBlocked(f"{CLOUDFLARE_TOKEN} on {url}")
    if response is None or not response.ok:
        status = response.status if response else "no response"
        raise RuntimeError(f"County listing could not be loaded: {url} ({status})")
    return html


def is_complete_pdf(data: bytes) -> bool:
    """Starts as a PDF and has the end-of-file marker near its end."""
    return data[:4] == b"%PDF" and b"%%EOF" in data[-2048:]


async def fetch_pdf(page, url: str) -> bytes:
    result = await page.evaluate(
        """async ([url, timeout]) => {
          const r = await fetch(url, {credentials: 'include', signal: AbortSignal.timeout(timeout)});
          const buf = await r.arrayBuffer();
          const bytes = new Uint8Array(buf);
          let binary = '';
          const chunk = 0x8000;
          for (let i = 0; i < bytes.length; i += chunk) {
            binary += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
          }
          // Content-Length counts compressed bytes when the body was compressed.
          const length = r.headers.get('content-encoding') ? null : r.headers.get('content-length');
          return {status: r.status, type: r.headers.get('content-type'), length, b64: btoa(binary)};
        }""",
        [url, FETCH_TIMEOUT],
    )
    data = base64.b64decode(result["b64"])
    if data[:4] != b"%PDF":
        raise RuntimeError(f"not a PDF from {url} status={result.get('status')} type={result.get('type')} magic={data[:20]!r}")
    if result.get("status") != 200:
        raise RuntimeError(f"PDF refused from {url} status={result.get('status')}")
    stated = str(result.get("length") or "")
    if not is_complete_pdf(data) or (stated.isdigit() and len(data) < int(stated)):
        raise RuntimeError(f"incomplete PDF from {url} bytes={len(data)} stated={stated or 'none'}")
    return data


async def fetch_with_retry(page, url: str, listing_url: str, retries: list[int]) -> bytes:
    """fetch_pdf() with backoff. retries[0] is what is left of the run's allowance.

    The county site refuses single files now and then (403 with an HTML page)
    and serves the same file later. Raises the last error when tries run out.
    """
    for wait in (*RETRY_WAITS, None):
        try:
            return await fetch_pdf(page, url)
        except Exception as exc:
            if wait is None or retries[0] <= 0:
                raise
            retries[0] -= 1
            print(f"RETRY {exc}", file=sys.stderr)
        await asyncio.sleep(wait * random.uniform(0.5, 1.5))
        try:
            await goto(page, listing_url)
        except CloudflareBlocked:
            raise
        except Exception as exc:
            print(f"RETRY listing did not reload: {exc}", file=sys.stderr)
    raise AssertionError("unreachable")


def is_held(meeting: dict, doc: dict) -> bool:
    """True when this exact county file is on disk and matches its recorded hash."""
    have = (meeting.get("documents") or {}).get(doc["type"]) or {}
    if not have.get("sha256") or not have.get("path") or have.get("media_id") != doc.get("media_id"):
        return False
    path = ROOT / have["path"]
    return path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == have["sha256"]


def maybe_bump_sequence(existing: dict, updates: dict) -> None:
    watched = ("time", "end_time", "location", "source_url")
    if any(updates.get(k) and existing.get(k) and updates.get(k) != existing.get(k) for k in watched):
        existing["sequence"] = int(existing.get("sequence") or 0) + 1


async def main_async(args) -> int:
    config = load_config()
    cache_html = CACHE / "listings"
    cache_html.mkdir(parents=True, exist_ok=True)
    try:
        pw, browser, context, page = await open_browser()
    except Exception as exc:
        print(f"{CLOUDFLARE_TOKEN}: no browser ({exc})", file=sys.stderr)
        print(CLOUDFLARE_TOKEN)
        return 2
    try:
        upcoming_html = await goto(page, config["sources"]["upcoming"])
        (cache_html / "upcoming.html").write_text(upcoming_html, encoding="utf-8")
        recent0 = await goto(page, config["sources"]["recent"])
        (cache_html / "recent-p0.html").write_text(recent0, encoding="utf-8")
        pages = pager_pages(recent0, config["sources"]["recent"])
        recents = {0: recent0}
        for n in pages:
            if n == 0:
                continue
            html = await goto(page, f"{config['sources']['recent']}?page={n}")
            recents[n] = html
            (cache_html / f"recent-p{n}.html").write_text(html, encoding="utf-8")
            await asyncio.sleep(0.3)
        pz_html = await goto(page, config["sources"]["planningZoning"])
        (cache_html / "planning-zoning.html").write_text(pz_html, encoding="utf-8")

        upcoming = parse_listing(upcoming_html, "upcoming")
        if not upcoming:
            raise RuntimeError("Empty upcoming listing; keeping previous BOCC schedule.")
        recent_rows = []
        for n in sorted(recents):
            parsed = parse_listing(recents[n], f"recent-p{n}")
            if not parsed:
                raise RuntimeError(f"No meetings parsed on recent page {n}; keeping previous schedule.")
            recent_rows.extend(parsed)
        # de-dupe recent by date+path
        seen = set()
        recent = []
        for row in recent_rows:
            key = (row["date"], row.get("source_path"))
            if key in seen:
                continue
            seen.add(key)
            recent.append(row)

        fp = {
            "upcoming": fingerprint(upcoming),
            "recent": fingerprint(recent),
            "pz": hashlib.sha256(pz_html.encode("utf-8", "replace")).hexdigest(),
            "checked_at": datetime.now(TZ).isoformat(timespec="seconds"),
        }
        bundle = load_meetings()
        reconcile(bundle, load_schedule(), upcoming, recent)
        today = today_local()
        cutoff = (today - timedelta(days=548)).isoformat()  # re-hash last ~18 months
        downloads = []
        def apply_row(row, listing_status: str):
            existing = None
            mid = meeting_id("bocc", row["date"])
            for m in bundle.get("meetings") or []:
                if m.get("id") == mid:
                    existing = m
                    break
            updates = {
                "id": mid,
                "body": "bocc",
                "date": row["date"],
                "title": "County Commissioners Meeting",
                "time": row.get("time") or config["bocc"]["defaultTime"],
                "end_time": row.get("end_time"),
                "source_url": row.get("source_url"),
                "source_path": row.get("source_path"),
                "location": config["location"]["address"],
                "status": listing_status if row["date"] <= today.isoformat() else "scheduled",
            }
            if existing:
                # A stale row without minutes cannot undo an editor's decision.
                if existing.get("status") in RETIRED or existing.get("status") == "held":
                    updates["status"] = existing["status"]
                maybe_bump_sequence(existing, updates)
            meeting = upsert_meeting(bundle, updates)
            for doc in row.get("documents") or []:
                have = (meeting.get("documents") or {}).get(doc["type"]) or {}
                need = (not have.get("sha256")) or (have.get("media_id") != doc.get("media_id")) or (row["date"] >= cutoff)
                if need:
                    downloads.append((meeting, doc))
                else:
                    have.setdefault("source_url", doc.get("source_url"))
                    have.setdefault("media_id", doc.get("media_id"))

        for row in recent:
            apply_row(row, "held")
        for row in upcoming:
            apply_row(row, "scheduled")

        rule = pz_rule_from_html(pz_html, config["pz"]["ruleText"])
        pz_upcoming = refresh_pz(bundle, config, today)

        fetched = skipped = failed = recheck_failed = 0
        # unique by meeting id + type
        unique = []
        seen_dl = set()
        for meeting, doc in downloads:
            key = (meeting["id"], doc["type"], doc["media_id"])
            if key in seen_dl:
                continue
            seen_dl.add(key)
            unique.append((meeting, doc))
        held = [is_held(meeting, doc) for meeting, doc in unique]
        staged = {}
        blocked = None
        in_a_row = 0
        retries = [MAX_RETRIES]
        # Documents not held yet go first, while the retry allowance is full.
        for i in sorted(range(len(unique)), key=lambda i: held[i]):
            meeting, doc = unique[i]
            cache = CACHE / "pdfs" / f"{meeting['date']}-{doc['type']}-media{doc['media_id']}.pdf"
            data = None
            if args.use_cache and cache.exists() and is_complete_pdf(cache.read_bytes()):
                # still re-fetch recent unless --cache-only
                if args.cache_only or meeting["date"] < cutoff:
                    data = cache.read_bytes()
                    skipped += 1
            if data is None and args.cache_only:
                failed += 1
                continue
            if data is None:
                try:
                    if blocked:
                        raise blocked  # the site is challenging the browser: stop asking
                    data = await fetch_with_retry(page, doc["source_url"], config["sources"]["recent"], retries)
                except Exception as exc:
                    if isinstance(exc, CloudflareBlocked):
                        blocked = exc
                    label = "RECHECK_FAILED" if held[i] else "FAIL"
                    note = " (held file kept)" if held[i] else ""
                    print(f"{label} {meeting['date']} {doc['type']} media {doc['media_id']}: {exc}{note}", file=sys.stderr)
                    if held[i]:
                        recheck_failed += 1
                    else:
                        failed += 1
                    in_a_row += 1
                    if not blocked:
                        await asyncio.sleep(min(FAILURE_PAUSE * in_a_row, FAILURE_PAUSE_MAX) * random.uniform(0.5, 1.5))
                    continue
                in_a_row = 0
                cache.parent.mkdir(parents=True, exist_ok=True)
                cache.write_bytes(data)
                fetched += 1
                await asyncio.sleep(0.35)
            staged[i] = (meeting, doc, cache)

        # Nothing came through at all: save nothing and keep the comparison baseline.
        if (failed or recheck_failed) and not fetched:
            if blocked:
                raise blocked
            print(f"failed={failed} recheck_failed={recheck_failed}; nothing downloaded; "
                  "keeping previous schedule and fingerprint", file=sys.stderr)
            return 1
        # Canonical PDFs and version history are written only here, after every
        # download has ended, in listing order.
        for _, (meeting, doc, cache) in sorted(staged.items()):
            data = cache.read_bytes()
            existing_hash = ((meeting.get("documents") or {}).get(doc["type"]) or {}).get("sha256")
            new_hash = hashlib.sha256(data).hexdigest()
            if existing_hash and existing_hash != new_hash:
                meeting["sequence"] = int(meeting.get("sequence") or 0) + 1
            store_document(
                meeting,
                doc["type"],
                data,
                source_url=doc.get("source_url"),
                media_id=doc.get("media_id"),
                original_filename=doc.get("original_filename") or doc.get("title"),
                imported_from="grayco.org",
            )

            if doc["type"] == "minutes":
                minutes_received(bundle, meeting)

        validate(bundle)
        # The listings were read completely, so meetings and schedule advance
        # together. The fingerprint also covers media ids: it stays at the last
        # state that was fully taken in while a listed document is still missing.
        # (Retries do not depend on it: a document without a stored hash and
        # media id is requested on every run.)
        fp_path = DATA / "listing-fingerprint.json"
        if failed:
            fp = json.loads(fp_path.read_text(encoding="utf-8")) if fp_path.exists() else None
        save_meetings(bundle)
        save_schedule({
            "bocc_upcoming": [
                {"date": r["date"], "time": r.get("time"), "end_time": r.get("end_time"), "source_url": r.get("source_url")}
                for r in upcoming
            ],
            "pz": pz_schedule(config, pz_upcoming, rule),
            "sources": config["sources"],
            "fingerprint": fp,
        })
        if not failed:
            fp_path.write_text(json.dumps(fp, indent=2) + "\n", encoding="utf-8")
        # Last, and only when everything above is saved: the intake reads this line.
        print(f"recent={len(recent)} upcoming={len(upcoming)} downloads={fetched} reused={skipped} "
              f"failed={failed} recheck_failed={recheck_failed}")
        return 1 if failed else 0
    except CloudflareBlocked as exc:
        print(str(exc), file=sys.stderr)
        print(CLOUDFLARE_TOKEN)
        return 2
    finally:
        try:
            await browser.close()
        except Exception:
            pass
        try:
            await pw.stop()
        except Exception:
            pass


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--use-cache", action="store_true", help="Reuse cached PDFs when present (still re-fetch recent unless --cache-only).")
    parser.add_argument("--cache-only", action="store_true", help="Do not hit /media at all; only parse listings and import from _cache/pdfs.")
    args = parser.parse_args()
    if args.cache_only:
        args.use_cache = True
    code = asyncio.run(main_async(args))
    raise SystemExit(code)


if __name__ == "__main__":
    main()
