#!/usr/bin/env python3
"""Build the first meetings.json / schedule.json from scraped listings and cached PDFs."""
from __future__ import annotations

import json
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (  # noqa: E402
    CACHE, ROOT, TZ, load_config, load_meetings, meeting_id, parse_hhmm,
    pz_schedule, refresh_pz, save_meetings, save_schedule, store_document,
    today_local, upsert_meeting,
)

PARSED = CACHE / "listings" / "parsed.json"
PZ_HTML = CACHE / "listings" / "planning-zoning.html"


def parse_listed_time(raw: str | None) -> tuple[str | None, str | None]:
    if not raw:
        return None, None
    text = raw.strip().lower().replace(" ", "")
    # 9am-9pm
    m = re.match(r"(\d{1,2}(?::\d{2})?(?:am|pm))-(\d{1,2}(?::\d{2})?(?:am|pm))", text)
    if m:
        start = parse_hhmm(m.group(1))
        end = parse_hhmm(m.group(2))
        return start.strftime("%H:%M"), end.strftime("%H:%M")
    try:
        return parse_hhmm(text).strftime("%H:%M"), None
    except Exception:
        return None, None


def pz_rule_from_html(html: str) -> str | None:
    m = re.search(
        r"Planning and Zoning Committee will be holding their monthly meetings on the ((?:[ap]\.m\.|[^.<])+)",
        html,
        re.I,
    )
    if m:
        sentence = "The Gray County Planning and Zoning Committee will be holding their monthly meetings on the " + m.group(1)
        sentence = re.sub(r"\s+", " ", sentence).strip()
        return sentence
    return None


def main() -> None:
    config = load_config()
    parsed = json.loads(PARSED.read_text(encoding="utf-8"))
    bundle = load_meetings()
    for row in parsed.get("meetings") or []:
        start, end = parse_listed_time(row.get("time"))
        meeting = upsert_meeting(bundle, {
            "id": meeting_id("bocc", row["date"]),
            "body": "bocc",
            "date": row["date"],
            "title": "County Commissioners Meeting",
            "time": start or config["bocc"]["defaultTime"],
            "end_time": end,
            "source_url": row.get("source_url"),
            "source_path": row.get("source_path"),
            "location": config["location"]["address"],
            "status": "held" if row["date"] < today_local().isoformat() else "scheduled",
        })
        for doc in row.get("documents") or []:
            cache = CACHE / "pdfs" / f"{row['date']}-{doc['type']}-media{doc['media_id']}.pdf"
            if cache.exists() and cache.read_bytes()[:4] == b"%PDF":
                store_document(
                    meeting,
                    doc["type"],
                    cache.read_bytes(),
                    source_url=doc.get("source_url"),
                    media_id=doc.get("media_id"),
                    original_filename=doc.get("original_filename"),
                    imported_from="grayco.org",
                )
            else:
                meeting.setdefault("documents", {}).setdefault(doc["type"], {})
                meeting["documents"][doc["type"]].setdefault("media_id", doc.get("media_id"))
                meeting["documents"][doc["type"]].setdefault("source_url", doc.get("source_url"))
                meeting["documents"][doc["type"]].setdefault("pending", not cache.exists())

    upcoming_rows = []
    for row in parsed.get("upcoming") or []:
        start, end = parse_listed_time(row.get("time"))
        upsert_meeting(bundle, {
            "id": meeting_id("bocc", row["date"]),
            "body": "bocc",
            "date": row["date"],
            "title": "County Commissioners Meeting",
            "time": start or config["bocc"]["defaultTime"],
            "end_time": end,
            "source_url": row.get("source_url"),
            "source_path": row.get("source_path"),
            "location": config["location"]["address"],
            "status": "scheduled",
        })
        upcoming_rows.append({"date": row["date"], "time": start, "end_time": end, "source_url": row.get("source_url")})

    rule = None
    if PZ_HTML.exists():
        rule = pz_rule_from_html(PZ_HTML.read_text(errors="replace"))
    rule = rule or config["pz"]["ruleText"]
    pz = refresh_pz(bundle, config, today_local())

    save_meetings(bundle)
    save_schedule({
        "bocc_upcoming": upcoming_rows,
        "pz": pz_schedule(config, pz, rule),
        "sources": config["sources"],
    })
    n = len(bundle["meetings"])
    with_docs = sum(1 for m in bundle["meetings"] if any((d or {}).get("sha256") for d in (m.get("documents") or {}).values()))
    print(f"meetings={n} with_files={with_docs}")


if __name__ == "__main__":
    main()
