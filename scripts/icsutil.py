"""iCalendar (RFC 5545) helpers with America/Chicago VTIMEZONE and stable UIDs."""
from __future__ import annotations

from datetime import datetime
from urllib.parse import urlencode

from bocc_changes import RETIRED
from common import PZ_NOTE, is_tentative

CHICAGO_VTIMEZONE = """BEGIN:VTIMEZONE
TZID:America/Chicago
X-LIC-LOCATION:America/Chicago
BEGIN:DAYLIGHT
TZOFFSETFROM:-0600
TZOFFSETTO:-0500
TZNAME:CDT
DTSTART:19700308T020000
RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=2SU
END:DAYLIGHT
BEGIN:STANDARD
TZOFFSETFROM:-0500
TZOFFSETTO:-0600
TZNAME:CST
DTSTART:19701101T020000
RRULE:FREQ=YEARLY;BYMONTH=11;BYDAY=1SU
END:STANDARD
END:VTIMEZONE""".replace("\n", "\r\n")


def fold(line: str) -> str:
    raw = line.encode("utf-8")
    if len(raw) <= 75:
        return line
    parts = []
    while raw:
        chunk = raw[:75]
        # do not split a UTF-8 sequence (leading bytes as well as continuations)
        while chunk:
            try:
                chunk.decode("utf-8")
                break
            except UnicodeDecodeError:
                chunk = chunk[:-1]
        if not chunk:
            chunk = raw[:1]
        parts.append(chunk.decode("utf-8"))
        raw = raw[len(chunk):]
        if raw:
            raw = b" " + raw
    return "\r\n".join(parts)


def escape(text: str) -> str:
    return (
        (text or "")
        .replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
    )


def local_stamp(dt: datetime) -> str:
    return dt.strftime("%Y%m%dT%H%M%S")


def utc_stamp(dt: datetime) -> str:
    from datetime import timezone
    return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def event_uid(meeting: dict, domain: str = "xxdccole.github.io") -> str:
    return meeting.get("uid") or f"{meeting.get('body','bocc')}-{meeting['date']}@{domain}"


def event_summary(meeting: dict) -> str:
    if meeting.get("body") == "pz":
        prefix = "Tentative: " if is_tentative(meeting) else ""
        return f"{prefix}Gray County Planning & Zoning — {meeting['date']}"
    if meeting.get("status") == "rescheduled":
        return f"Gray County Commission — moved to {meeting['rescheduled_to']}"
    if meeting.get("status") == "cancelled":
        return f"Cancelled: Gray County Commission — {meeting['date']}"
    if meeting.get("status") == "unconfirmed":
        return f"Date under review: Gray County Commission — {meeting['date']}"
    return f"Gray County Commission — {meeting['date']}"


def event_description(meeting: dict, config: dict, page_url: str) -> str:
    lines = [event_summary(meeting), page_url]
    if meeting.get("rescheduled_to"):
        lines.append("New date: " + config["baseUrl"] + "meetings/" + meeting["rescheduled_to"] + "/")
    if meeting.get("rescheduled_from"):
        lines.append("Originally scheduled for " + meeting["rescheduled_from"])
    if is_tentative(meeting):
        lines.append(PZ_NOTE)
    docs = meeting.get("documents") or {}
    if docs.get("agenda"):
        lines.append("Agenda: " + config["baseUrl"] + docs["agenda"]["path"])
    if docs.get("minutes"):
        lines.append("Minutes: " + config["baseUrl"] + docs["minutes"]["path"])
    if meeting.get("source_url"):
        lines.append("County page: " + meeting["source_url"])
    short = (meeting.get("summary") or {}).get("short")
    if short:
        lines.append("")
        lines.append(short)
    return "\n".join(lines)


def vevent(meeting: dict, config: dict, start: datetime, end: datetime, page_url: str, stamp: str) -> str:
    loc = meeting.get("location") or config["location"]["address"]
    seq = int(meeting.get("sequence") or 0)
    status = "CONFIRMED"
    if meeting.get("status") in RETIRED:
        status = "CANCELLED"
    elif meeting.get("status") == "unconfirmed" or is_tentative(meeting):
        status = "TENTATIVE"
    lines = [
        "BEGIN:VEVENT",
        f"UID:{event_uid(meeting)}",
        f"DTSTAMP:{stamp}",
        f"DTSTART;TZID=America/Chicago:{local_stamp(start)}",
        f"DTEND;TZID=America/Chicago:{local_stamp(end)}",
        f"SUMMARY:{escape(event_summary(meeting))}",
        f"LOCATION:{escape(loc)}",
        f"DESCRIPTION:{escape(event_description(meeting, config, page_url))}",
        f"URL:{page_url}",
        f"SEQUENCE:{seq}",
        f"STATUS:{status}",
        "TRANSP:TRANSPARENT" if status == "CANCELLED" or meeting.get("status") == "unconfirmed" else "TRANSP:OPAQUE",
        "END:VEVENT",
    ]
    return "\r\n".join(fold(line) for line in lines)


def vcalendar(name: str, events: list[str], url: str) -> str:
    header = [
        "BEGIN:VCALENDAR",
        "PRODID:-//Gray County Watch//EN",
        "VERSION:2.0",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{escape(name)}",
        "X-WR-TIMEZONE:America/Chicago",
        f"X-WR-CALDESC:{escape('Gray County, Kansas public meeting calendar from Gray County Watch.')}",
        f"URL:{url}",
    ]
    body = "\r\n".join(fold(line) for line in header) + "\r\n" + CHICAGO_VTIMEZONE + "\r\n"
    if events:
        body += "\r\n".join(events) + "\r\n"
    body += "END:VCALENDAR\r\n"
    return body


def google_template_url(summary: str, start: datetime, end: datetime, details: str, location: str) -> str:
    dates = f"{local_stamp(start)}/{local_stamp(end)}"
    query = urlencode(
        {
            "action": "TEMPLATE",
            "text": summary,
            "dates": dates,
            "ctz": "America/Chicago",
            "details": details,
            "location": location,
        }
    )
    return "https://calendar.google.com/calendar/render?" + query
