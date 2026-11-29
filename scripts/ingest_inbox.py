#!/usr/bin/env python3
"""Attach files dropped in inbox/incoming/ to the matching meeting.

Only files deliberately placed there are read. Sender, subject and other
message details are never copied into the public manifest.
"""
from __future__ import annotations

import json
import re
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (  # noqa: E402
    ROOT, TZ, convert_docx_to_pdf, find_meeting, load_config, load_meetings,
    meeting_id, save_meetings, sha256_bytes, store_document, strip_pdf_identity,
    today_local, upsert_meeting,
)

INCOMING = ROOT / "inbox" / "incoming"
PROCESSED = ROOT / "inbox" / "processed"
LOG = PROCESSED / "ingest-log.jsonl"

DATE_PATTERNS = [
    re.compile(r"(?P<date>20\d{2}-\d{2}-\d{2})"),
    re.compile(r"(?P<date>20\d{2}\d{2}\d{2})"),
]
TYPE_PATTERNS = [
    (re.compile(r"agenda[_-]?packet|packet", re.I), "packet"),
    (re.compile(r"agenda", re.I), "agenda"),
    (re.compile(r"minutes", re.I), "minutes"),
]


def normalize_date(raw: str) -> str:
    if "-" in raw:
        return raw
    return f"{raw[:4]}-{raw[4:6]}-{raw[6:8]}"


def infer_from_name(name: str) -> tuple[str | None, str | None]:
    day = None
    for pat in DATE_PATTERNS:
        m = pat.search(name)
        if m:
            day = normalize_date(m.group("date"))
            break
    dtype = None
    for pat, label in TYPE_PATTERNS:
        if pat.search(name):
            dtype = label
            break
    return day, dtype


def load_sidecar(path: Path) -> dict:
    sidecar = path.with_suffix(path.suffix + ".meta.json")
    if not sidecar.exists():
        sidecar = path.with_name(path.stem + ".meta.json")
    if sidecar.exists():
        return json.loads(sidecar.read_text(encoding="utf-8"))
    return {}


def ingest_file(path: Path, bundle: dict) -> dict:
    meta = load_sidecar(path)
    day, dtype = infer_from_name(path.name)
    day = meta.get("date") or day
    dtype = meta.get("type") or dtype or "agenda"
    body = meta.get("body") or "bocc"
    if not day:
        raise ValueError(f"Cannot infer meeting date from {path.name}; add a sidecar or rename the file.")
    datetime.strptime(day, "%Y-%m-%d")  # reject impossible dates
    if dtype not in {"agenda", "packet", "minutes"} or body not in {"bocc", "pz"}:
        raise ValueError(f"unsupported type {dtype!r} or body {body!r}")
    meeting = find_meeting(bundle, body, day)
    if meeting is None:
        meeting = upsert_meeting(bundle, {
            "id": meeting_id(body, day),
            "body": body,
            "date": day,
            "title": "County Commissioners Meeting" if body == "bocc" else "Planning and Zoning Committee",
            "time": load_config()["pz"]["time"] if body == "pz" else load_config()["bocc"]["defaultTime"],
            "location": load_config()["location"]["address"],
            "status": "held" if day < today_local().isoformat() else "scheduled",
            "documents": {},
        })
    data = path.read_bytes()
    source_sha = None
    current = (meeting.get("documents") or {}).get(dtype) or {}
    before = current.get("sha256")
    if path.suffix.lower() in {".docx", ".doc"}:
        # Convert away from docs/, so the published PDF is untouched until
        # store_document() has archived it. The Word file itself is not
        # published: it carries author metadata.
        source_sha = sha256_bytes(data)
        if current.get("source_sha256") == source_sha:
            return {"file": path.name, "date": day, "type": dtype, "sha256": before, "path": current["path"]}
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / f"source{path.suffix.lower()}"
            work.write_bytes(data)
            data = strip_pdf_identity(convert_docx_to_pdf(work, Path(tmp) / "out" / "converted.pdf").read_bytes())
        ext = "pdf"
        mime = "application/pdf"
    elif path.suffix.lower() == ".pdf" or data[:4] == b"%PDF":
        ext, mime = "pdf", "application/pdf"
    else:
        raise ValueError(f"{path.name} is not a PDF or Word document")
    if data[:4] != b"%PDF":
        raise ValueError(f"{path.name} does not contain a real PDF")
    doc = store_document(
        meeting,
        dtype,
        data,
        source_url=meta["source_url"] if str(meta.get("source_url") or "").startswith("https://www.grayco.org/") else None,
        media_id=None,
        original_filename=None,
        imported_from="inbox",
        mime=mime,
        ext=ext,
    )
    if source_sha:
        doc["source_sha256"] = source_sha
    if doc["sha256"] != before:
        meeting["sequence"] = int(meeting.get("sequence") or 0) + 1
    return {"file": path.name, "date": day, "type": dtype, "sha256": doc["sha256"], "path": doc["path"]}


def main() -> int:
    PROCESSED.mkdir(parents=True, exist_ok=True)
    files = sorted(
        p for p in INCOMING.iterdir()
        if p.is_file() and p.name not in {".gitkeep"} and not p.name.endswith(".meta.json")
    )
    if not files:
        print("No files in inbox/incoming/")
        return 0
    bundle = load_meetings()
    results = []
    for path in files:
        try:
            rec = ingest_file(path, bundle)
            rec["ok"] = True
            stamp = datetime.now(TZ).strftime("%Y%m%dT%H%M%S")
            dest = PROCESSED / f"{stamp}-{path.name}"
            shutil.move(str(path), str(dest))
            sidecar = path.with_name(path.stem + ".meta.json")
            if sidecar.exists():
                shutil.move(str(sidecar), str(PROCESSED / f"{stamp}-{sidecar.name}"))
            rec["processed"] = dest.name
            print(f"ingested {path.name} -> {rec['path']}")
        except Exception as exc:  # noqa: BLE001
            rec = {"file": path.name, "ok": False, "error": str(exc)}
            print(f"FAILED {path.name}: {exc}", file=sys.stderr)
        results.append(rec)
        with LOG.open("a", encoding="utf-8") as f:
            rec = dict(rec)
            rec["at"] = datetime.now(TZ).isoformat(timespec="seconds")
            f.write(json.dumps(rec) + "\n")
    save_meetings(bundle)
    failed = sum(1 for r in results if not r.get("ok"))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
