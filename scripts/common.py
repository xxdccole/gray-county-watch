"""Shared helpers for Gray County Watch."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
DOCS = ROOT / "docs"
TEXT = ROOT / "text"
SUMMARIES = ROOT / "summaries"
CACHE = ROOT / "_cache"
TZ = ZoneInfo("America/Chicago")
COURTHOUSE = "300 S. Main Street, Cimarron, KS 67835"
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
PZ_NOTE = (
    "Tentative. This date is generated from the published monthly rule on grayco.org/planning-zoning "
    "and has not been confirmed by a county posting. Individual meetings may be cancelled; "
    "confirm with the Zoning Administrator."
)


def today_local() -> date:
    return datetime.now(TZ).date()


def write_if_changed(path: Path, data: bytes) -> bool:
    """Write bytes only when they differ, so unchanged files are left alone."""
    if path.exists() and path.read_bytes() == data:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return True


def rel_posix(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def long_date(day: str, weekday: bool = False) -> str:
    d = date.fromisoformat(day)
    return f"{d:%A}, {d:%B} {d.day}, {d.year}" if weekday else f"{d:%B} {d.day}, {d.year}"


def save_json(path: Path, bundle: dict) -> bool:
    """Save JSON with a fresh "updated" stamp, but only if anything else changed."""
    if path.exists():
        old = json.loads(path.read_text(encoding="utf-8"))
        if {k: v for k, v in old.items() if k != "updated"} == {k: v for k, v in bundle.items() if k != "updated"}:
            return False
    bundle["updated"] = datetime.now(TZ).isoformat(timespec="seconds")
    return write_if_changed(path, (json.dumps(bundle, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))


def load_config() -> dict:
    return json.loads((DATA / "site-config.json").read_text(encoding="utf-8"))


def load_meetings() -> dict:
    path = DATA / "meetings.json"
    if not path.exists():
        return {"meetings": [], "updated": None}
    return json.loads(path.read_text(encoding="utf-8"))


def save_meetings(bundle: dict) -> None:
    meetings = sorted(bundle.get("meetings") or [], key=lambda m: (m.get("date") or "", m.get("body") or ""), reverse=True)
    bundle["meetings"] = meetings
    save_json(DATA / "meetings.json", bundle)


def load_schedule() -> dict:
    path = DATA / "schedule.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def save_schedule(bundle: dict) -> None:
    save_json(DATA / "schedule.json", bundle)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_date(value: str | None) -> date | None:
    if not value:
        return None
    return date.fromisoformat(value[:10])


def parse_hhmm(value: str | None, default: str = "09:00") -> time:
    raw = (value or default).strip().lower()
    raw = raw.replace(" ", "")
    m = re.match(r"^(\d{1,2}):(\d{2})(?::(\d{2}))?$", raw)
    if m:
        return time(int(m.group(1)), int(m.group(2)), int(m.group(3) or 0))
    m = re.match(r"^(\d{1,2})(?::(\d{2}))?(am|pm)$", raw)
    if m:
        hour = int(m.group(1))
        minute = int(m.group(2) or 0)
        ap = m.group(3)
        if ap == "am" and hour == 12:
            hour = 0
        if ap == "pm" and hour != 12:
            hour += 12
        return time(hour, minute)
    m = re.match(r"^(\d{1,2})(am|pm)$", raw)
    if m:
        return parse_hhmm(f"{m.group(1)}:00{m.group(2)}")
    return time.fromisoformat(default)


def meeting_bounds(meeting: dict, config: dict | None = None) -> tuple[datetime, datetime]:
    config = config or load_config()
    body = meeting.get("body") or "bocc"
    defaults = config.get(body) or config.get("bocc")
    default_time = defaults.get("defaultTime") or config["bocc"]["defaultTime"]
    duration = int(meeting.get("duration_minutes") or defaults.get("defaultDurationMinutes") or 180)
    day = parse_date(meeting["date"])
    start_t = parse_hhmm(meeting.get("time") or default_time, default_time)
    start = datetime.combine(day, start_t, tzinfo=TZ)
    if meeting.get("end_time"):
        end = datetime.combine(day, parse_hhmm(meeting["end_time"]), tzinfo=TZ)
        if end <= start:
            end += timedelta(days=1)
    else:
        end = start + timedelta(minutes=duration)
    return start, end


def meeting_id(body: str, day: str) -> str:
    return f"{body}-{day}"


def find_meeting(bundle: dict, body: str, day: str) -> dict | None:
    mid = meeting_id(body, day)
    for m in bundle.get("meetings") or []:
        if m.get("id") == mid or (m.get("body") == body and m.get("date") == day):
            return m
    return None


def upsert_meeting(bundle: dict, meeting: dict) -> dict:
    existing = find_meeting(bundle, meeting["body"], meeting["date"])
    if existing is None:
        meeting.setdefault("id", meeting_id(meeting["body"], meeting["date"]))
        meeting.setdefault("documents", {})
        bundle.setdefault("meetings", []).append(meeting)
        return meeting
    for key, value in meeting.items():
        if key == "documents":
            existing.setdefault("documents", {})
            for dtype, doc in (value or {}).items():
                if dtype not in existing["documents"]:
                    existing["documents"][dtype] = doc
        elif key == "id":
            continue
        elif value not in (None, "", [], {}):
            existing[key] = value
    return existing


def document_paths(day: str, dtype: str, ext: str = "pdf") -> tuple[Path, Path]:
    year = day[:4]
    doc_path = DOCS / year / day / f"{dtype}{ext if ext.startswith('.') else '.' + ext}"
    text_path = TEXT / year / day / f"{dtype}.txt"
    return doc_path, text_path


def extract_pdf_text(pdf_path: Path) -> str:
    result = subprocess.run(
        ["pdftotext", "-layout", "-enc", "UTF-8", str(pdf_path), "-"],
        check=False,
        capture_output=True,
    )
    text = result.stdout.decode("utf-8", "replace")
    if not text.strip():
        result = subprocess.run(
            ["pdftotext", "-enc", "UTF-8", str(pdf_path), "-"],
            check=False,
            capture_output=True,
        )
        text = result.stdout.decode("utf-8", "replace")
    return text.replace("\x0c", "\n").strip() + ("\n" if text.strip() else "")


def convert_docx_to_pdf(docx_path: Path, dest_pdf: Path) -> Path:
    dest_pdf.parent.mkdir(parents=True, exist_ok=True)
    outdir = dest_pdf.parent
    soffice = shutil.which("soffice") or next(
        (str(p) for p in (Path(r"C:\Program Files\LibreOffice\program\soffice.exe"),) if p.exists()), None)
    if not soffice:
        raise RuntimeError("LibreOffice is not installed: install it, or save the document as a PDF first")
    result = subprocess.run(
        [soffice, "--headless", "--convert-to", "pdf", "--outdir", str(outdir), str(docx_path)],
        check=False,
        capture_output=True,
        text=True,
        errors="replace",
    )
    produced = outdir / (docx_path.stem + ".pdf")
    if not produced.exists():
        raise RuntimeError(f"LibreOffice failed to convert {docx_path}: {result.stderr}")
    if produced.resolve() != dest_pdf.resolve():
        produced.replace(dest_pdf)
    return dest_pdf


def store_document(meeting: dict, dtype: str, data: bytes, *, source_url: str | None, media_id: str | None,
                   original_filename: str | None, imported_from: str, mime: str = "application/pdf",
                   ext: str = "pdf") -> dict:
    day = meeting["date"]
    dest, text_dest = document_paths(day, dtype, ext)
    dest.parent.mkdir(parents=True, exist_ok=True)
    digest = sha256_bytes(data)
    docs = meeting.setdefault("documents", {})
    existing = docs.get(dtype)
    if existing and existing.get("sha256") == digest and dest.exists():
        return existing
    if existing and existing.get("sha256") and existing["sha256"] != digest:
        versions = existing.setdefault("versions", [])
        versions.append({
            "sha256": existing["sha256"],
            "bytes": existing.get("bytes"),
            "source_url": existing.get("source_url"),
            "replaced": datetime.now(TZ).isoformat(timespec="seconds"),
            "path": existing.get("path"),
        })
        # Archive the prior file before writing the new one, and never
        # overwrite an earlier archived version.
        if dest.exists():
            old = dest.read_bytes()
            n = len(versions)
            archive = dest.with_name(f"{dtype}-v{n}{dest.suffix}")
            while archive.exists() and archive.read_bytes() != old:
                n += 1
                archive = dest.with_name(f"{dtype}-v{n}{dest.suffix}")
            archive.write_bytes(old)
            if archive.read_bytes() != old:
                raise RuntimeError(f"could not archive {dest} before replacing it")
            versions[-1]["sha256"] = sha256_bytes(old)
            versions[-1]["path"] = rel_posix(archive)
    dest.write_bytes(data)
    text = ""
    if ext == "pdf" and data[:4] == b"%PDF":
        text = extract_pdf_text(dest)
        text_dest.parent.mkdir(parents=True, exist_ok=True)
        text_dest.write_bytes(text.replace("\r\n", "\n").encode("utf-8"))
    doc = {
        "path": rel_posix(dest),
        "text_path": rel_posix(text_dest) if text else None,
        "media_id": media_id or (existing or {}).get("media_id"),
        "source_url": source_url,
        "original_filename": original_filename,
        "sha256": digest,
        "bytes": len(data),
        "mime": mime,
        "imported_from": imported_from,
        "imported_at": datetime.now(TZ).isoformat(timespec="seconds"),
        "versions": (existing or {}).get("versions") or [],
    }
    docs[dtype] = doc
    return doc


def nth_weekday(year: int, month: int, weekday: int, nth: int) -> date | None:
    """weekday: Monday=0 ... Sunday=6. nth: 1-based."""
    first = date(year, month, 1)
    delta = (weekday - first.weekday()) % 7
    day = first + timedelta(days=delta + 7 * (nth - 1))
    if day.month != month:
        return None
    return day


def pz_dates(start: date, end: date, nth: int = 2, weekday: int = 2) -> list[date]:
    days = []
    year, month = start.year, start.month
    while date(year, month, 1) <= end.replace(day=1):
        day = nth_weekday(year, month, weekday, nth)
        if day and start <= day <= end:
            days.append(day)
        if month == 12:
            year, month = year + 1, 1
        else:
            month += 1
    return days


def strip_pdf_identity(data: bytes) -> bytes:
    """Remove author/creator metadata from a PDF we converted ourselves."""
    import io
    from pypdf import PdfReader, PdfWriter
    reader = PdfReader(io.BytesIO(data))
    title = (reader.metadata or {}).get("/Title")
    writer = PdfWriter()
    for page in reader.pages:  # copies pages only: no Info dictionary, no XMP
        writer.add_page(page)
    writer.metadata = {"/Title": str(title)} if title else {}
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def is_tentative(meeting: dict) -> bool:
    """A P&Z date is tentative until a county posting (or a document) confirms it."""
    return (meeting.get("body") == "pz" and not meeting.get("confirmed")
            and not any((d or {}).get("sha256") for d in (meeting.get("documents") or {}).values()))


def is_published(meeting: dict, today: date) -> bool:
    """Generated P&Z dates that passed without confirmation are never published."""
    return not (is_tentative(meeting) and meeting["date"] < today.isoformat())


def refresh_pz(bundle: dict, config: dict, today: date) -> list[str]:
    """Regenerate upcoming P&Z dates from the rule in site-config.json.

    Past, unconfirmed dates are dropped, as are future unconfirmed dates that no
    longer match the configured rule. Confirmed dates are never touched.
    """
    pz = config["pz"]
    days = {d.isoformat() for d in pz_dates(today, date(today.year + 1, 12, 31), nth=int(pz["nth"]),
                                            weekday=WEEKDAYS.index(pz["weekday"].lower()))}
    bundle["meetings"] = [m for m in bundle.get("meetings") or []
                          if not is_tentative(m) or m["date"] in days]
    for day in sorted(days):
        existing = find_meeting(bundle, "pz", day)
        if existing is not None and not is_tentative(existing):
            continue
        if existing is not None and existing.get("time") != pz["time"]:
            existing["sequence"] = int(existing.get("sequence") or 0) + 1
        upsert_meeting(bundle, {
            "id": meeting_id("pz", day),
            "body": "pz",
            "date": day,
            "title": "Planning and Zoning Committee",
            "time": pz["time"],
            "source_url": config["sources"]["planningZoning"],
            "location": config["location"]["address"],
            "status": "tentative",
            "schedule_note": PZ_NOTE,
        })
    return sorted(m["date"] for m in bundle["meetings"]
                  if m.get("body") == "pz" and m["date"] >= today.isoformat())


def pz_schedule(config: dict, upcoming: list[str], rule_text: str | None = None) -> dict:
    pz = config["pz"]
    return {
        "rule_text": rule_text or pz["ruleText"],
        "source_url": config["sources"]["planningZoning"],
        "weekday": pz["weekday"],
        "nth": int(pz["nth"]),
        "time": pz["time"],
        "upcoming": upcoming,
    }


def base_url(config: dict | None = None) -> str:
    config = config or load_config()
    url = config["baseUrl"]
    return url if url.endswith("/") else url + "/"


def meeting_page_url(meeting: dict, config: dict | None = None) -> str:
    if meeting.get("body") == "pz":
        return f"{base_url(config)}meetings/pz/{meeting['date']}/"
    return f"{base_url(config)}meetings/{meeting['date']}/"


def meeting_page_path(meeting: dict) -> str:
    if meeting.get("body") == "pz":
        return f"meetings/pz/{meeting['date']}/index.html"
    return f"meetings/{meeting['date']}/index.html"


def public_url(rel: str, config: dict | None = None) -> str:
    return base_url(config) + rel.lstrip("/")


ASSETS = ("css/style.css", "js/share.js", "js/search.js", "js/kora.js")


def asset_version(rel: str) -> str:
    """Short content hash of a static asset, used as a cache-busting query."""
    data = (ROOT / rel).read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()[:10]


def asset_url(rel: str, config: dict | None = None) -> str:
    return f"{public_url(rel, config)}?v={asset_version(rel)}"
