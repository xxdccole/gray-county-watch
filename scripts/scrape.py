#!/usr/bin/env python3
"""Daily check of grayco.org listings and Planning & Zoning page.

Uses Google Chrome (Playwright channel=chrome) when available, then Playwright
Chromium. In-page fetch() is required for /media/{id} PDFs because Cloudflare
blocks context.request and Chrome's PDF viewer intercepts navigations.

Exit codes:
  0 success
  2 CLOUDFLARE_BLOCKED (prints that token)
  1 other failure
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import json
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).resolve().parent))
import context_scrape
from common import (  # noqa: E402
    CACHE, DATA, ROOT, TZ, load_config, load_meetings, meeting_id, parse_hhmm,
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


COUNTY_HOSTS = {"www.grayco.org", "grayco.org"}


async def goto(page, url: str, *, recent=False) -> str:
    def valid(html):
        return html.strip() and not is_challenge("", html) and (not recent or parse_listing(html, "recent"))

    try:
        if page is None:
            raise CloudflareBlocked("County browser unavailable")
        html = await browser_listing(page, url)
        if context_scrape.configured() and not valid(html):
            raise RuntimeError("Empty county listing")
        return html
    except Exception:
        recovered = await asyncio.to_thread(context_scrape.recover, url, COUNTY_HOSTS,
                                            rendered=True, cap=10 * 1024 * 1024)
        if recovered:
            html = recovered[3].decode()
            if valid(html):
                return html
        raise


async def browser_listing(page, url: str) -> str:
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


async def fetch_pdf(page, url: str) -> bytes:
    result = await page.evaluate(
        """async (url) => {
          const r = await fetch(url, {credentials: 'include'});
          const buf = await r.arrayBuffer();
          const bytes = new Uint8Array(buf);
          let binary = '';
          const chunk = 0x8000;
          for (let i = 0; i < bytes.length; i += chunk) {
            binary += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
          }
          return {status: r.status, type: r.headers.get('content-type'), b64: btoa(binary)};
        }""",
        url,
    )
    data = base64.b64decode(result["b64"])
    if data[:4] != b"%PDF":
        raise RuntimeError(f"not a PDF from {url} status={result.get('status')} type={result.get('type')} magic={data[:20]!r}")
    return data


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
        if not context_scrape.configured():
            print(CLOUDFLARE_TOKEN)
            return 2
        pw = browser = page = None
    try:
        upcoming_html = await goto(page, config["sources"]["upcoming"])
        (cache_html / "upcoming.html").write_text(upcoming_html, encoding="utf-8")
        recent0 = await goto(page, config["sources"]["recent"], recent=True)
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
        recent_rows = []
        for n in sorted(recents):
            recent_rows.extend(parse_listing(recents[n], f"recent-p{n}"))
        if not recent_rows:
            raise RuntimeError("No meeting rows could be parsed from the county's recent listings.")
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
        (DATA / "listing-fingerprint.json").write_text(json.dumps(fp, indent=2) + "\n", encoding="utf-8")

        bundle = load_meetings()
        today = today_local()
        cutoff = (today - timedelta(days=548)).isoformat()  # re-hash last ~18 months
        downloads = []
        def apply_row(row, status_if_new: str):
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
                "status": "held" if row["date"] < today.isoformat() else "scheduled",
            }
            if existing:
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

        fetched = skipped = failed = 0
        # unique by meeting id + type
        unique = []
        seen_dl = set()
        for meeting, doc in downloads:
            key = (meeting["id"], doc["type"], doc["media_id"])
            if key in seen_dl:
                continue
            seen_dl.add(key)
            unique.append((meeting, doc))
        for meeting, doc in unique:
            cache = CACHE / "pdfs" / f"{meeting['date']}-{doc['type']}-media{doc['media_id']}.pdf"
            data = None
            if args.use_cache and cache.exists() and cache.read_bytes()[:4] == b"%PDF":
                # still re-fetch recent unless --cache-only
                if args.cache_only or meeting["date"] < cutoff:
                    data = cache.read_bytes()
                    skipped += 1
            if data is None:
                err = None
                for attempt in range(3 if page is not None else 0):
                    try:
                        data = await fetch_pdf(page, doc["source_url"])
                        break
                    except CloudflareBlocked:
                        raise
                    except Exception as exc:
                        err = exc
                        if attempt < 2:
                            try:
                                await browser_listing(page, config["sources"]["recent"])
                            except Exception:
                                break
                            await asyncio.sleep(1.5)
                if data is None:
                    recovered = await asyncio.to_thread(context_scrape.recover, doc["source_url"], COUNTY_HOSTS,
                                                        rendered=False, cap=50 * 1024 * 1024, pdf=True)
                    if recovered:
                        data = recovered[3]
                    elif page is None:
                        err = "County browser unavailable"
                if data is None:
                    print(f"FAIL {meeting['date']} {doc['type']} media {doc['media_id']}: {err}", file=sys.stderr)
                    failed += 1
                    continue
                cache.parent.mkdir(parents=True, exist_ok=True)
                cache.write_bytes(data)
                fetched += 1
                await asyncio.sleep(0.35)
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
        print(f"recent={len(recent)} upcoming={len(upcoming)} downloads={fetched} reused={skipped} failed={failed}")
        if failed:
            return 1
        return 0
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
