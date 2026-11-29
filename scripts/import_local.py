#!/usr/bin/env python3
"""Import a local folder of dated public meeting documents into the archive.

Reads from --src and never writes back. SHA-256 dedup against official copies.
Only files named with a meeting date are considered. Names matching a pattern in
the untracked file _cache/import-exclude.txt (one regex per line) are skipped.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (  # noqa: E402
    CACHE, convert_docx_to_pdf, load_config, load_meetings,
    meeting_id, save_meetings, store_document, strip_pdf_identity, today_local,
    upsert_meeting,
)

EXCLUDE_FILE = CACHE / "import-exclude.txt"
DATE_RE = re.compile(r"(20\d{2})[-_]?(\d{2})[-_]?(\d{2})")


def infer_date(name: str) -> str | None:
    stem = Path(name).name
    compact = re.sub(r"[^0-9A-Za-z]", "", stem)
    m = re.search(r"(20\d{2})(\d{2})(\d{2})", compact)
    if not m:
        m = DATE_RE.search(stem)
        if not m:
            return None
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"


def infer_type(name: str) -> str:
    n = name.lower()
    if "agenda" in n:
        return "agenda"
    if "packet" in n:
        return "packet"
    return "minutes"


def allowed(path: Path) -> bool:
    patterns = [ln.strip() for ln in EXCLUDE_FILE.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if any(re.search(p, str(path), re.I) for p in patterns):
        return False
    # skip giant consolidated compilations if named as such
    if re.search(r"(consolidated|compiled|all.?minutes|combined.?minutes)", path.name, re.I):
        return False
    return True


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--src", required=True)
    args = parser.parse_args()
    src = Path(args.src)
    if not EXCLUDE_FILE.exists():
        raise SystemExit(f"refusing to import: first create {EXCLUDE_FILE} with the name patterns to skip")
    if not src.exists():
        print(f"no source directory {src}")
        return
    config = load_config()
    bundle = load_meetings()
    imported = skipped_dup = skipped = 0
    for path in sorted(src.rglob("*")):
        if not path.is_file():
            continue
        if path.name.startswith("."):
            continue
        if not allowed(path):
            skipped += 1
            continue
        lower = path.name.lower()
        if lower.endswith((".docx", ".doc")):
            dtype = infer_type(path.name)
            day = infer_date(path.name)
            if not day:
                print(f"skip undated {path}")
                skipped += 1
                continue
            tmp_pdf = CACHE / "converted" / (path.stem + ".pdf")
            if not tmp_pdf.exists() or tmp_pdf.stat().st_mtime < path.stat().st_mtime:
                convert_docx_to_pdf(path, tmp_pdf)
            data = strip_pdf_identity(tmp_pdf.read_bytes())
            meeting = upsert_meeting(bundle, {
                "id": meeting_id("bocc", day),
                "body": "bocc",
                "date": day,
                "title": "County Commissioners Meeting",
                "time": config["bocc"]["defaultTime"],
                "location": config["location"]["address"],
                "status": "held" if day < today_local().isoformat() else "scheduled",
            })
            existing = (meeting.get("documents") or {}).get(dtype) or {}
            if existing.get("sha256"):
                # still store if different file (version) or skip if same
                from common import sha256_bytes
                if existing["sha256"] == sha256_bytes(data):
                    skipped_dup += 1
                    continue
            store_document(meeting, dtype, data, source_url=None, media_id=None,
                           original_filename=None, imported_from="manual")
            imported += 1
            continue
        if lower.endswith(".pdf"):
            # skip very large compilations (> 1.5MB likely combined books)
            if path.stat().st_size > 1_500_000:
                print(f"skip large compilation {path.name} ({path.stat().st_size} bytes)")
                skipped += 1
                continue
            day = infer_date(path.name)
            dtype = infer_type(path.name)
            if not day:
                print(f"skip undated {path}")
                skipped += 1
                continue
            data = path.read_bytes()
            if data[:4] != b"%PDF":
                skipped += 1
                continue
            meeting = upsert_meeting(bundle, {
                "id": meeting_id("bocc", day),
                "body": "bocc",
                "date": day,
                "title": "County Commissioners Meeting",
                "time": config["bocc"]["defaultTime"],
                "location": config["location"]["address"],
                "status": "held" if day < today_local().isoformat() else "scheduled",
            })
            from common import sha256_bytes
            existing = (meeting.get("documents") or {}).get(dtype) or {}
            digest = sha256_bytes(data)
            if existing.get("sha256") == digest:
                skipped_dup += 1
                continue
            if existing.get("sha256") and existing.get("imported_from") == "grayco.org":
                # official copy already on file; keep it, only add if this is a new type (e.g. agenda)
                # If same type and different hash, keep official as current and archive this? Prefer official.
                skipped_dup += 1
                continue
            store_document(meeting, dtype, data, source_url=None, media_id=None,
                           original_filename=None, imported_from="manual")
            imported += 1
            continue
        skipped += 1
    save_meetings(bundle)
    print(f"imported={imported} already_present={skipped_dup} skipped={skipped}")


if __name__ == "__main__":
    main()
